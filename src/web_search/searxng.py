from __future__ import annotations

import asyncio
from typing import Any

from .config import Settings
from .flaresolverr import FlareSolverrClient
from .models import SearchResult
from .quality import clean_and_rank_results


class SearchError(RuntimeError):
    pass


class SearxNGClient:
    def __init__(self, settings: Settings, client: Any | None = None) -> None:
        self.settings = settings
        self._client = client
        self._owns_client = client is None
        self.warnings: list[str] = []
        self.diagnostics: list[dict[str, str]] = []
        self.queries_used: list[str] = []

    async def __aenter__(self) -> "SearxNGClient":
        if self._client is None:
            import httpx

            self._client = httpx.AsyncClient(
                timeout=self.settings.search_timeout_seconds,
                headers={
                    "User-Agent": self.settings.user_agent,
                    "Accept": "application/json",
                },
                follow_redirects=True,
            )
        return self

    async def __aexit__(self, *_: object) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    async def search(
        self,
        query: str,
        max_results: int = 10,
        category: str | None = None,
        freshness: str | None = None,
        source_policy: str = "any",
    ) -> list[SearchResult]:
        if not query.strip():
            raise ValueError("Search query cannot be empty")
        if self._client is None:
            raise RuntimeError("Use SearxNGClient as an async context manager")

        params = {
            "q": query,
            "format": "json",
            "pageno": 1,
            "safesearch": self.settings.safesearch,
            "language": self.settings.language,
        }
        if category:
            params["categories"] = category
        if freshness:
            params["time_range"] = freshness

        queries = _query_variants(query)
        self.queries_used = queries
        payloads = await asyncio.gather(
            *(
                self._search_engines(
                    {**params, "q": search_query},
                    self.settings.searxng_engines,
                )
                for search_query in queries
            )
        )
        payload = _merge_payloads(payloads)
        self.warnings = _engine_warnings(payload)
        self.diagnostics = _engine_diagnostics(payload)

        if (
            not payload.get("results")
            and self.settings.flaresolverr_enabled
            and _should_try_flaresolverr(self.diagnostics)
        ):
            try:
                flare_payloads = await asyncio.gather(
                    *(
                        FlareSolverrClient(self.settings, self._client).search_duckduckgo(
                            search_query
                        )
                        for search_query in queries
                    )
                )
                flare_payload = _merge_payloads(flare_payloads)
                flare_diagnostics = _engine_diagnostics(flare_payload)
                self.diagnostics.extend(
                    item for item in flare_diagnostics if item not in self.diagnostics
                )
                self.warnings.extend(
                    warning
                    for warning in _engine_warnings(flare_payload)
                    if warning not in self.warnings
                )
                if flare_payload.get("results"):
                    payload = flare_payload
                    reason = "DuckDuckGo recovered through FlareSolverr fallback"
                    self.warnings.append(reason)
                    self.diagnostics.append(
                        {
                            "engine": "flaresolverr-duckduckgo",
                            "category": "fallback_used",
                            "reason": reason,
                        }
                    )
            except Exception as exc:
                reason = f"FlareSolverr fallback failed: {exc}"
                self.warnings.append(reason)
                self.diagnostics.append(
                    {
                        "engine": "flaresolverr-duckduckgo",
                        "category": "unknown",
                        "reason": str(exc),
                    }
                )

        if not payload.get("results") and self.settings.searxng_fallback_engines:
            try:
                fallback_payload = await self._search_engines(
                    params, self.settings.searxng_fallback_engines
                )
                fallback_warnings = _engine_warnings(fallback_payload)
                fallback_diagnostics = _engine_diagnostics(fallback_payload)
                self.warnings.extend(
                    warning for warning in fallback_warnings if warning not in self.warnings
                )
                self.diagnostics.extend(
                    item for item in fallback_diagnostics if item not in self.diagnostics
                )
                if fallback_payload.get("results"):
                    payload = fallback_payload
                    fallback_reason = (
                        "Primary engines returned no results; "
                        f"used fallback engines: {self.settings.searxng_fallback_engines}"
                    )
                    self.warnings.append(fallback_reason)
                    self.diagnostics.append(
                        {
                            "engine": "fallback",
                            "category": "fallback_used",
                            "reason": fallback_reason,
                        }
                    )
            except Exception as exc:
                self.warnings.append(f"Fallback search failed: {exc}")
                self.diagnostics.append(
                    {
                        "engine": "fallback",
                        "category": "unknown",
                        "reason": str(exc),
                    }
                )

        raw_results = []
        for rank, item in enumerate(payload.get("results", [])):
            url = str(item.get("url") or "").strip()
            title = str(item.get("title") or url).strip()
            if not url:
                continue
            raw_results.append(
                SearchResult(
                    title=title,
                    url=url,
                    snippet=str(item.get("content") or "").strip(),
                    engine=_engine_name(item),
                    published_date=_published_date(item),
                    search_rank=rank,
                    provider_score=float(item.get("score") or 0.0),
                    engine_count=_engine_count(item),
                )
            )
        results = clean_and_rank_results(
            raw_results,
            query,
            max_results,
            source_policy=source_policy,
        )
        if raw_results and not results and source_policy == "primary":
            self.warnings.append("Primary-source filtering removed all search results")
            self.diagnostics.append(
                {
                    "engine": "quality-filter",
                    "category": "source_policy",
                    "reason": "No result matched the requested primary-source policy",
                }
            )
        return results

    async def _search_engines(
        self, base_params: dict[str, Any], engines: str
    ) -> dict[str, Any]:
        engine_names = [item.strip() for item in engines.split(",") if item.strip()]
        if not engine_names:
            engine_names = [""]

        async def request(engine: str) -> dict[str, Any]:
            params = dict(base_params)
            if engine:
                params["engines"] = engine
            try:
                response = await self._client.get(
                    self.settings.searxng_url, params=params
                )
                response.raise_for_status()
                return response.json()
            except Exception as exc:
                return {
                    "results": [],
                    "unresponsive_engines": [[engine or "default", str(exc)]],
                }

        payloads = await asyncio.gather(*(request(engine) for engine in engine_names))
        return _merge_payloads(payloads)


def _merge_payloads(payloads: list[dict[str, Any]]) -> dict[str, Any]:
        merged: dict[str, dict[str, Any]] = {}
        warnings: list[Any] = []
        for payload in payloads:
            warnings.extend(payload.get("unresponsive_engines", []))
            for item in payload.get("results", []):
                url = str(item.get("url") or "")
                if not url:
                    continue
                engines_for_item = item.get("engines")
                if not isinstance(engines_for_item, list):
                    engine = item.get("engine")
                    engines_for_item = [engine] if engine else []
                if url not in merged:
                    copy = dict(item)
                    copy["engines"] = list(dict.fromkeys(engines_for_item))
                    merged[url] = copy
                    continue
                existing = merged[url]
                existing["score"] = float(existing.get("score") or 0) + float(
                    item.get("score") or 0
                )
                existing["engines"] = list(
                    dict.fromkeys(
                        list(existing.get("engines") or []) + engines_for_item
                    )
                )
        results = sorted(
            merged.values(),
            key=lambda item: float(item.get("score") or 0),
            reverse=True,
        )
        return {"results": results, "unresponsive_engines": warnings}


def _query_variants(query: str) -> list[str]:
    import re

    original = query.strip()
    lower = original.lower()
    variants = [original]
    if "money making" in lower and ("idea" in lower or "ideas" in lower):
        year_match = re.search(r"\b20\d{2}\b", original)
        year = f" {year_match.group(0)}" if year_match else ""
        variants.append(f"profitable small business ideas side hustles{year}")
    elif "youtube shorts automation" in lower:
        variants.append("YouTube Shorts automation workflow guide case study")
    return list(dict.fromkeys(variants))[:2]


def _engine_name(item: dict[str, Any]) -> str | None:
    engines = item.get("engines")
    if isinstance(engines, list) and engines:
        return ",".join(str(engine) for engine in engines)
    engine = item.get("engine")
    return str(engine) if engine else None


def _engine_count(item: dict[str, Any]) -> int:
    engines = item.get("engines")
    return max(1, len(engines)) if isinstance(engines, list) else 1


def _engine_warnings(payload: dict[str, Any]) -> list[str]:
    warnings = []
    for item in _engine_diagnostics(payload):
        warnings.append(
            f"SearXNG engine {item['engine']} [{item['category']}]: {item['reason']}"
        )
    return warnings


def _engine_diagnostics(payload: dict[str, Any]) -> list[dict[str, str]]:
    diagnostics = []
    for item in payload.get("unresponsive_engines", []):
        if isinstance(item, (list, tuple)) and item:
            engine = str(item[0])
            reason = str(item[1]).strip() if len(item) > 1 else ""
            if not reason:
                reason = "unresponsive"
            diagnostics.append(
                {
                    "engine": engine,
                    "category": _classify_engine_issue(reason),
                    "reason": reason,
                }
            )
    return diagnostics


def _classify_engine_issue(reason: str) -> str:
    lower = reason.lower()
    if any(term in lower for term in ("captcha", "verify", "verification", "unusual traffic", "human")):
        return "verification"
    if "timeout" in lower or "timed out" in lower:
        return "timeout"
    if any(term in lower for term in ("suspended", "too many requests", "rate limit", "ratelimit", "429")):
        return "rate_limited"
    if any(term in lower for term in ("connect", "network", "dns", "name resolution")):
        return "network"
    if any(term in lower for term in ("parse", "list index out of range", "indexerror")):
        return "parse_error"
    return "unknown"


def _should_try_flaresolverr(diagnostics: list[dict[str, str]]) -> bool:
    return any(
        item.get("engine") == "duckduckgo"
        and item.get("category") in {"verification", "timeout", "network"}
        for item in diagnostics
    )


def _published_date(item: dict[str, Any]) -> str | None:
    value = item.get("publishedDate") or item.get("published_date")
    if value is None:
        return None
    return value.isoformat() if hasattr(value, "isoformat") else str(value)
