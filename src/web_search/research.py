from __future__ import annotations

import asyncio
import re
import uuid
from contextlib import AsyncExitStack
from time import monotonic
from typing import Any

from .config import Settings
from .extract import ContentExtractor
from .fetch import FetchError, PageFetcher
from .models import EvidenceChunk, ResearchReport, SearchResult
from .quality import hostname
from .searxng import SearchError, SearxNGClient
from .storage import EvidenceStore, create_store


class WebResearchTool:
    def __init__(
        self,
        settings: Settings | None = None,
        store: EvidenceStore | None = None,
        search_client: Any | None = None,
        fetch_client: Any | None = None,
    ) -> None:
        self.settings = settings or Settings.from_env()
        self.store = store or create_store(
            self.settings.store,
            self.settings.qdrant_url,
            self.settings.qdrant_collection,
            self.settings.qdrant_ttl_hours,
        )
        self._search_client = search_client
        self._fetch_client = fetch_client
        self.extractor = ContentExtractor(self.settings)

    async def search(
        self,
        query: str,
        max_results: int = 10,
        category: str | None = None,
        freshness: str | None = None,
        source_policy: str = "any",
    ) -> list[SearchResult]:
        async with SearxNGClient(self.settings, self._search_client) as client:
            return await client.search(
                query, max_results, category, freshness, source_policy
            )

    async def research(
        self,
        query: str,
        mode: str = "standard",
        session_id: str | None = None,
        category: str | None = None,
        freshness: str | None = None,
        source_policy: str = "any",
        require_cross_check: bool = False,
    ) -> ResearchReport:
        if not query.strip():
            raise ValueError("Research query cannot be empty")
        limits = self.settings.limits_for(mode)
        session_id = session_id or uuid.uuid4().hex
        started = monotonic()
        deadline = started + limits.max_total_seconds
        warnings: list[str] = []
        queries = self._initial_queries(query, limits.max_queries)
        queries_used: list[str] = []
        all_results: list[SearchResult] = []
        seen_urls: set[str] = set()
        fetched_pages = 0

        async with AsyncExitStack() as stack:
            searcher = await stack.enter_async_context(
                SearxNGClient(self.settings, self._search_client)
            )
            fetcher = await stack.enter_async_context(
                PageFetcher(self.settings, self._fetch_client)
            )

            for round_number in range(1, limits.max_search_rounds + 1):
                if monotonic() >= deadline:
                    warnings.append("Research time budget reached")
                    break
                round_queries = queries[: limits.max_queries - len(queries_used)]
                if not round_queries:
                    break
                round_results: list[tuple[str, SearchResult]] = []

                for search_query in round_queries:
                    try:
                        results = await searcher.search(
                            search_query,
                            limits.max_results_per_query,
                            category,
                            freshness,
                            source_policy,
                        )
                        queries_used.append(search_query)
                        warnings.extend(
                            warning
                            for warning in searcher.warnings
                            if warning not in warnings
                        )
                        all_results.extend(results)
                        round_results.extend((search_query, item) for item in results)
                    except SearchError as exc:
                        warnings.append(str(exc))

                for search_query, result in round_results:
                    if fetched_pages >= limits.max_pages_to_fetch or monotonic() >= deadline:
                        break
                    if result.url in seen_urls:
                        continue
                    seen_urls.add(result.url)
                    try:
                        remaining = max(0.25, deadline - monotonic())
                        page = await asyncio.wait_for(
                            fetcher.fetch(
                                result.url,
                                timeout_seconds=int(
                                    min(self.settings.fetch_timeout_seconds, remaining)
                                )
                                or 1,
                            ),
                            timeout=remaining,
                        )
                        fetched_pages += 1
                        evidence = self.extractor.extract(
                            page=page,
                            result=result,
                            query=query,
                            session_id=session_id,
                            search_query=search_query,
                            search_round=round_number,
                            max_chunks=limits.max_chunks_per_page,
                        )
                        if evidence.chunks:
                            await self.store.add(evidence.chunks)
                        elif evidence.discarded_reason:
                            warnings.append(f"{result.url}: {evidence.discarded_reason}")
                    except (FetchError, TimeoutError, asyncio.TimeoutError) as exc:
                        warnings.append(f"{result.url}: {exc}")

                current = await self.store.search(session_id, query, limit=20)
                enough, confidence = evaluate_evidence(current)
                if require_cross_check and not _has_cross_check(current):
                    enough = False
                if enough or round_number >= limits.max_search_rounds:
                    break
                queries = self._followup_queries(query, current, queries_used)

        evidence = await self.store.search(session_id, query, limit=20)
        enough, confidence = evaluate_evidence(evidence)
        source_summary = summarize_sources(evidence, _deduplicate_results(all_results))
        if require_cross_check and not source_summary["cross_checked"]:
            enough = False
            warning = "Cross-check required but evidence has fewer than two primary source domains"
            if warning not in warnings:
                warnings.append(warning)
        return ResearchReport(
            query=query,
            session_id=session_id,
            mode=mode,
            queries_used=queries_used,
            search_results=_deduplicate_results(all_results),
            evidence=evidence,
            elapsed_seconds=round(monotonic() - started, 3),
            enough_evidence=enough,
            confidence=confidence,
            warnings=warnings,
            source_summary=source_summary,
        )

    @staticmethod
    def _initial_queries(query: str, limit: int) -> list[str]:
        queries = [query.strip()]
        lower = query.lower()
        if limit > 1 and not any(term in lower for term in ("official", "documentation", "docs")):
            queries.append(f"{query.strip()} official documentation")
        return queries[:limit]

    @staticmethod
    def _followup_queries(
        query: str, evidence: list[EvidenceChunk], used: list[str]
    ) -> list[str]:
        existing = " ".join(item.text for item in evidence[:5]).lower()
        candidates = [
            f"{query} primary source",
            f"{query} technical details",
            f"{query} latest",
        ]
        return [
            candidate
            for candidate in candidates
            if candidate not in used
            and len(set(_terms(candidate)) - set(_terms(existing))) > 0
        ][:2]


def evaluate_evidence(chunks: list[EvidenceChunk]) -> tuple[bool, float]:
    if not chunks:
        return False, 0.0
    domains = {re.sub(r"^www\.", "", _domain(item.url)) for item in chunks}
    strong = [item for item in chunks if item.relevance_score >= 0.45]
    average_relevance = sum(item.relevance_score for item in chunks[:8]) / min(
        8, len(chunks)
    )
    average_credibility = sum(item.credibility_score for item in chunks[:8]) / min(
        8, len(chunks)
    )
    diversity = min(1.0, len(domains) / 3)
    confidence = round(
        min(1.0, 0.5 * average_relevance + 0.3 * average_credibility + 0.2 * diversity),
        3,
    )
    return len(strong) >= 2 and len(domains) >= 2 and confidence >= 0.58, confidence


def summarize_sources(
    evidence: list[EvidenceChunk], results: list[SearchResult]
) -> dict[str, Any]:
    evidence_domains = sorted({hostname(item.url) for item in evidence if hostname(item.url)})
    primary_domains = sorted(
        {hostname(item.url) for item in evidence if item.is_primary_source and hostname(item.url)}
    )
    quality_counts: dict[str, int] = {}
    for item in evidence:
        quality_counts[item.source_quality] = quality_counts.get(item.source_quality, 0) + 1
    return {
        "evidence_domains": evidence_domains,
        "primary_source_domains": primary_domains,
        "cross_checked": len(primary_domains) >= 2,
        "quality_counts": quality_counts,
        "result_count": len(results),
    }


def _has_cross_check(evidence: list[EvidenceChunk]) -> bool:
    return len({hostname(item.url) for item in evidence if item.is_primary_source}) >= 2


def _deduplicate_results(results: list[SearchResult]) -> list[SearchResult]:
    best: dict[str, SearchResult] = {}
    for result in results:
        if result.url not in best or result.score > best[result.url].score:
            best[result.url] = result
    return sorted(best.values(), key=lambda item: item.score, reverse=True)


def _domain(url: str) -> str:
    from urllib.parse import urlsplit

    return urlsplit(url).hostname or ""


def _terms(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]{3,}", text.lower())
