from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(slots=True)
class SearchResult:
    title: str
    url: str
    snippet: str = ""
    engine: str | None = None
    published_date: str | None = None
    search_rank: int = 0
    provider_score: float = 0.0
    engine_count: int = 1
    score: float = 0.0
    source_type: str = "web"
    source_quality: str = "secondary"
    is_primary_source: bool = False
    freshness_score: float | None = None
    result_confidence: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class FetchedPage:
    url: str
    final_url: str
    status_code: int
    content_type: str
    html: str
    elapsed_seconds: float


@dataclass(slots=True)
class EvidenceChunk:
    text: str
    url: str
    title: str
    section_heading: str | None = None
    relevance_score: float = 0.0
    credibility_score: float = 0.0
    source_type: str = "web"
    source_quality: str = "secondary"
    is_primary_source: bool = False
    published_date: str | None = None
    search_query: str = ""
    search_round: int = 1
    session_id: str = ""
    timestamp: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class PageEvidence:
    url: str
    title: str
    source_type: str
    published_date: str | None
    source_quality: str = "secondary"
    is_primary_source: bool = False
    chunks: list[EvidenceChunk] = field(default_factory=list)
    discarded_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "title": self.title,
            "source_type": self.source_type,
            "source_quality": self.source_quality,
            "is_primary_source": self.is_primary_source,
            "published_date": self.published_date,
            "extracted_chunks": [chunk.to_dict() for chunk in self.chunks],
            "discarded_reason": self.discarded_reason,
        }


@dataclass(slots=True)
class ResearchReport:
    query: str
    session_id: str
    mode: str
    queries_used: list[str]
    search_results: list[SearchResult]
    evidence: list[EvidenceChunk]
    elapsed_seconds: float
    enough_evidence: bool
    confidence: float
    warnings: list[str] = field(default_factory=list)
    source_summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "session_id": self.session_id,
            "mode": self.mode,
            "queries_used": self.queries_used,
            "search_results": [item.to_dict() for item in self.search_results],
            "evidence": [item.to_dict() for item in self.evidence],
            "elapsed_seconds": self.elapsed_seconds,
            "enough_evidence": self.enough_evidence,
            "confidence": self.confidence,
            "warnings": self.warnings,
            "source_summary": self.source_summary,
        }
