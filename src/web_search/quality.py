from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .models import SearchResult

BAD_TITLE_TERMS = {"sponsored", "advertisement", "promoted"}
BAD_URL_PARTS = ("/ads/", "/sponsored/", "/promo/", "affiliate")
TRACKING_PARAMS = {
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
    "ref",
    "ref_src",
    "utm_campaign",
    "utm_content",
    "utm_medium",
    "utm_source",
    "utm_term",
}
LOW_VALUE_DOMAINS = {
    "facebook.com",
    "instagram.com",
    "pinterest.com",
    "tiktok.com",
}
DISCUSSION_DOMAINS = {
    "medium.com",
    "reddit.com",
    "stackoverflow.com",
    "youtube.com",
}
OFFICIAL_HINTS = (
    ".gov",
    ".edu",
    "docs.",
    "developer.",
    "github.com",
    "readthedocs.io",
)
PRIMARY_SOURCE_TYPES = {"government", "official_docs", "research", "github"}
SOURCE_QUALITY_BY_TYPE = {
    "government": "official",
    "official_docs": "official",
    "research": "academic",
    "github": "primary",
    "community": "user_generated",
    "web": "secondary",
}
OFFICIAL_DOMAINS = {
    "kremlin.ru",
    "en.kremlin.ru",
    "special.kremlin.ru",
    "en.special.kremlin.ru",
    "europa.eu",
    "europarl.europa.eu",
    "un.org",
    "who.int",
}
GOVERNMENT_SUFFIXES = (
    ".gov",
    ".gov.uk",
    ".gov.in",
    ".gc.ca",
    ".gouv.fr",
)
TERM_ALIASES = {
    "money": {"income", "profit", "profitable", "revenue", "earning", "earnings"},
    "making": {"make", "earn", "earning", "profitable", "profit"},
    "idea": {"ideas", "business", "businesses", "hustle", "hustles"},
    "youtube": {"youtube", "youtu"},
    "automation": {"automate", "automated", "automation", "workflow"},
    "president": {"president", "presidential", "head", "leader"},
}


def hostname(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


def canonicalize_url(url: str) -> str:
    parsed = urlsplit(url.strip())
    filtered_query = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if key.lower() not in TRACKING_PARAMS and not key.lower().startswith("utm_")
    ]
    path = parsed.path.rstrip("/") or "/"
    return urlunsplit(
        (parsed.scheme.lower(), parsed.netloc.lower(), path, urlencode(filtered_query), "")
    )


def classify_source(url: str) -> str:
    domain = hostname(url)
    if domain in OFFICIAL_DOMAINS or any(
        domain.endswith(f".{official}") for official in OFFICIAL_DOMAINS
    ):
        return "government"
    if domain.endswith(GOVERNMENT_SUFFIXES):
        return "government"
    if domain.endswith(".edu") or "arxiv.org" in domain:
        return "research"
    if "github.com" in domain:
        return "github"
    if any(hint in domain for hint in ("docs.", "developer.", "readthedocs.io")):
        return "official_docs"
    if domain in DISCUSSION_DOMAINS or any(domain.endswith(f".{d}") for d in DISCUSSION_DOMAINS):
        return "community"
    return "web"


def credibility_score(url: str, source_type: str | None = None) -> float:
    source_type = source_type or classify_source(url)
    scores = {
        "government": 0.95,
        "official_docs": 0.92,
        "research": 0.90,
        "github": 0.82,
        "community": 0.55,
        "web": 0.65,
    }
    return scores.get(source_type, 0.60)


def source_quality(source_type: str) -> str:
    return SOURCE_QUALITY_BY_TYPE.get(source_type, "secondary")


def is_primary_source(source_type: str) -> bool:
    return source_type in PRIMARY_SOURCE_TYPES


def freshness_score(published_date: str | None, now: datetime | None = None) -> float | None:
    if not published_date:
        return None
    parsed = _parse_date(published_date)
    if parsed is None:
        return None
    now = now or datetime.now(timezone.utc)
    age_days = max(0.0, (now - parsed).total_seconds() / 86_400)
    if age_days <= 1:
        return 1.0
    if age_days <= 7:
        return 0.9
    if age_days <= 31:
        return 0.75
    if age_days <= 365:
        return 0.5
    if age_days <= 365 * 3:
        return 0.25
    return 0.1


def result_confidence(result: SearchResult) -> float:
    freshness = result.freshness_score if result.freshness_score is not None else 0.5
    agreement = min(1.0, result.engine_count / 3)
    return round(
        min(
            1.0,
            0.5 * result.score
            + 0.25 * credibility_score(result.url, result.source_type)
            + 0.15 * agreement
            + 0.10 * freshness,
        ),
        4,
    )


def _parse_date(value: str) -> datetime | None:
    cleaned = value.strip()
    if not cleaned:
        return None
    normalized = cleaned.replace("Z", "+00:00")
    for candidate in (normalized, normalized[:10]):
        try:
            parsed = datetime.fromisoformat(candidate)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc)
        except ValueError:
            pass
    year_match = re.search(r"\b(20\d{2}|19\d{2})\b", cleaned)
    if year_match:
        return datetime(int(year_match.group(1)), 1, 1, tzinfo=timezone.utc)
    return None


def _looks_promotional(result: SearchResult) -> bool:
    title_words = set(re.findall(r"[a-z]+", result.title.lower()))
    combined_url = result.url.lower()
    return bool(title_words & BAD_TITLE_TERMS) or any(
        part in combined_url for part in BAD_URL_PARTS
    )


def _terms(text: str) -> set[str]:
    terms = set(re.findall(r"[a-z0-9]{2,}", text.lower()))
    normalized = set(terms)
    for term in terms:
        if len(term) > 4 and term.endswith("ies"):
            normalized.add(f"{term[:-3]}y")
        elif len(term) > 3 and term.endswith("s"):
            normalized.add(term[:-1])
    return normalized


def _concept_overlap(query_terms: set[str], text_terms: set[str]) -> float:
    if not query_terms:
        return 0.0
    matched = 0
    for term in query_terms:
        alternatives = TERM_ALIASES.get(term, {term}) | {term}
        if alternatives & text_terms:
            matched += 1
    return matched / len(query_terms)


def clean_and_rank_results(
    results: list[SearchResult],
    query: str,
    limit: int,
    max_per_domain: int = 2,
    source_policy: str = "any",
) -> list[SearchResult]:
    query_terms = _terms(query)
    seen_urls: set[str] = set()
    domains: Counter[str] = Counter()
    ranked: list[SearchResult] = []

    for result in results:
        try:
            result.url = canonicalize_url(result.url)
        except ValueError:
            continue
        parsed = urlsplit(result.url)
        domain = hostname(result.url)
        if parsed.scheme not in {"http", "https"} or not domain:
            continue
        if result.url in seen_urls or domain in LOW_VALUE_DOMAINS:
            continue
        if _looks_promotional(result) or domains[domain] >= max_per_domain:
            continue

        text_terms = _terms(f"{result.title} {result.snippet}")
        overlap = _concept_overlap(query_terms, text_terms)
        rank_component = 1 / (1 + max(0, result.search_rank))
        provider_component = min(1.0, max(0.0, result.provider_score))
        agreement_component = min(1.0, result.engine_count / 3)
        source_type = classify_source(result.url)
        if source_policy == "primary" and not is_primary_source(source_type):
            continue
        quality = credibility_score(result.url, source_type)
        diversity_penalty = 0.08 * domains[domain]
        official_bonus = (
            0.18
            if source_type in {"government", "official_docs"}
            else 0.06
            if any(hint in domain for hint in OFFICIAL_HINTS)
            else 0
        )
        result.source_type = source_type
        result.source_quality = source_quality(source_type)
        result.is_primary_source = is_primary_source(source_type)
        result.freshness_score = freshness_score(result.published_date)
        result.score = round(
            min(
                1.0,
                0.34 * overlap
                + 0.14 * rank_component
                + 0.16 * provider_component
                + 0.08 * agreement_component
                + 0.28 * quality
                + official_bonus
                - diversity_penalty,
            ),
            4,
        )
        result.result_confidence = result_confidence(result)
        seen_urls.add(result.url)
        domains[domain] += 1
        ranked.append(result)

    ranked.sort(key=lambda item: item.score, reverse=True)
    return ranked[:limit]
