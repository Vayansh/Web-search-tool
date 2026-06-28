from __future__ import annotations

import os
from dataclasses import dataclass


def _bool_env(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True, slots=True)
class ResearchLimits:
    max_total_seconds: float
    max_search_rounds: int
    max_queries: int
    max_results_per_query: int
    max_pages_to_fetch: int
    max_chunks_per_page: int
    fetch_pages: bool = True


MODES: dict[str, ResearchLimits] = {
    "fast": ResearchLimits(5, 1, 1, 8, 1, 2, True),
    "standard": ResearchLimits(20, 1, 2, 10, 3, 3, True),
    "deep": ResearchLimits(75, 3, 5, 10, 10, 5, True),
}


@dataclass(frozen=True, slots=True)
class Settings:
    searxng_url: str = "http://localhost:8080/search"
    searxng_engines: str = "duckduckgo"
    searxng_fallback_engines: str = "google,bing"
    language: str = "en"
    safesearch: int = 1
    search_timeout_seconds: float = 5.0
    fetch_timeout_seconds: float = 10.0
    user_agent: str = "LocalAssistantWebResearch/0.1"
    flaresolverr_enabled: bool = True
    flaresolverr_url: str = "http://localhost:8191/v1"
    flaresolverr_timeout_seconds: float = 45.0
    allow_private_urls: bool = False
    min_extracted_characters: int = 250
    max_response_bytes: int = 5_000_000
    store: str = "memory"
    qdrant_url: str = "http://localhost:6333"
    qdrant_collection: str = "temporary_web_research"
    qdrant_ttl_hours: int = 24

    @classmethod
    def from_env(cls) -> "Settings":
        defaults = cls()
        return cls(
            searxng_url=os.getenv("SEARXNG_URL", defaults.searxng_url),
            searxng_engines=os.getenv(
                "SEARXNG_ENGINES", defaults.searxng_engines
            ),
            searxng_fallback_engines=os.getenv(
                "SEARXNG_FALLBACK_ENGINES",
                defaults.searxng_fallback_engines,
            ),
            language=os.getenv("WEB_SEARCH_LANGUAGE", defaults.language),
            safesearch=int(
                os.getenv("WEB_SEARCH_SAFESEARCH", str(defaults.safesearch))
            ),
            search_timeout_seconds=float(
                os.getenv(
                    "WEB_SEARCH_SEARCH_TIMEOUT",
                    str(defaults.search_timeout_seconds),
                )
            ),
            fetch_timeout_seconds=float(
                os.getenv(
                    "WEB_SEARCH_FETCH_TIMEOUT",
                    str(defaults.fetch_timeout_seconds),
                )
            ),
            user_agent=os.getenv("WEB_SEARCH_USER_AGENT", defaults.user_agent),
            flaresolverr_enabled=_bool_env(
                "WEB_SEARCH_FLARESOLVERR_ENABLED", defaults.flaresolverr_enabled
            ),
            flaresolverr_url=os.getenv(
                "WEB_SEARCH_FLARESOLVERR_URL", defaults.flaresolverr_url
            ),
            flaresolverr_timeout_seconds=float(
                os.getenv(
                    "WEB_SEARCH_FLARESOLVERR_TIMEOUT",
                    str(defaults.flaresolverr_timeout_seconds),
                )
            ),
            allow_private_urls=_bool_env("WEB_SEARCH_ALLOW_PRIVATE_URLS", False),
            min_extracted_characters=int(
                os.getenv(
                    "WEB_SEARCH_MIN_EXTRACTED_CHARACTERS",
                    str(defaults.min_extracted_characters),
                )
            ),
            max_response_bytes=int(
                os.getenv(
                    "WEB_SEARCH_MAX_RESPONSE_BYTES",
                    str(defaults.max_response_bytes),
                )
            ),
            store=os.getenv("WEB_SEARCH_STORE", defaults.store).lower(),
            qdrant_url=os.getenv("QDRANT_URL", defaults.qdrant_url),
            qdrant_collection=os.getenv(
                "QDRANT_COLLECTION", defaults.qdrant_collection
            ),
            qdrant_ttl_hours=int(
                os.getenv(
                    "WEB_SEARCH_QDRANT_TTL_HOURS",
                    str(defaults.qdrant_ttl_hours),
                )
            ),
        )

    def limits_for(self, mode: str) -> ResearchLimits:
        try:
            return MODES[mode]
        except KeyError as exc:
            raise ValueError(f"Unknown research mode: {mode!r}") from exc
