from __future__ import annotations

import html
import re
from html.parser import HTMLParser

from .config import Settings
from .models import EvidenceChunk, FetchedPage, PageEvidence, SearchResult
from .quality import credibility_score, is_primary_source, source_quality
from .ranking import chunk_sections, rank_chunks


class _ReadableHTMLParser(HTMLParser):
    BLOCKED = {"script", "style", "noscript", "svg", "canvas", "nav", "footer"}
    HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocked_depth = 0
        self.in_heading = False
        self.current_heading = ""
        self.heading_parts: list[str] = []
        self.sections: list[tuple[str, str]] = []
        self.text_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self.BLOCKED:
            self.blocked_depth += 1
        if self.blocked_depth:
            return
        if tag in self.HEADINGS:
            self._flush_section()
            self.in_heading = True
            self.heading_parts = []
        elif tag in {"p", "li", "blockquote", "pre", "br"}:
            self.text_parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self.BLOCKED and self.blocked_depth:
            self.blocked_depth -= 1
            return
        if self.blocked_depth:
            return
        if tag in self.HEADINGS:
            self.current_heading = " ".join(self.heading_parts).strip()
            self.in_heading = False
            self.heading_parts = []
        elif tag in {"p", "li", "blockquote", "pre"}:
            self.text_parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self.blocked_depth:
            return
        cleaned = re.sub(r"\s+", " ", data).strip()
        if cleaned:
            if self.in_heading:
                self.heading_parts.append(cleaned)
            else:
                self.text_parts.append(cleaned + " ")

    def _flush_section(self) -> None:
        text = re.sub(r"\n{3,}", "\n\n", "".join(self.text_parts)).strip()
        if text:
            self.sections.append((self.current_heading, text))
        self.text_parts = []

    def finish(self) -> list[tuple[str, str]]:
        self._flush_section()
        return self.sections


class ContentExtractor:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def extract(
        self,
        page: FetchedPage,
        result: SearchResult,
        query: str,
        session_id: str,
        search_query: str,
        search_round: int,
        max_chunks: int,
    ) -> PageEvidence:
        text = self._trafilatura_text(page.html, page.final_url)
        sections = _sections_from_text(text) if text else _fallback_sections(page.html)
        total_text = "\n".join(section for _, section in sections)
        result_source_quality = (
            source_quality(result.source_type)
            if result.source_quality == "secondary"
            else result.source_quality
        )
        result_is_primary = result.is_primary_source or is_primary_source(result.source_type)
        if len(total_text) < self.settings.min_extracted_characters:
            return PageEvidence(
                url=page.final_url,
                title=result.title,
                source_type=result.source_type,
                published_date=result.published_date,
                source_quality=result_source_quality,
                is_primary_source=result_is_primary,
                discarded_reason="extracted content was too short",
            )

        candidates = chunk_sections(sections)
        ranked = rank_chunks(query, candidates, max_chunks)
        credibility = credibility_score(page.final_url, result.source_type)
        chunks = [
            EvidenceChunk(
                text=item.text,
                url=page.final_url,
                title=result.title,
                section_heading=item.heading,
                relevance_score=item.score,
                credibility_score=credibility,
                source_type=result.source_type,
                source_quality=result_source_quality,
                is_primary_source=result_is_primary,
                published_date=result.published_date,
                search_query=search_query,
                search_round=search_round,
                session_id=session_id,
            )
            for item in ranked
        ]
        return PageEvidence(
            url=page.final_url,
            title=result.title,
            source_type=result.source_type,
            published_date=result.published_date,
            source_quality=result_source_quality,
            is_primary_source=result_is_primary,
            chunks=chunks,
        )

    @staticmethod
    def _trafilatura_text(raw_html: str, url: str) -> str | None:
        try:
            import trafilatura
        except ImportError:
            return None
        return trafilatura.extract(
            raw_html,
            url=url,
            include_comments=False,
            include_tables=True,
            include_links=False,
            output_format="txt",
            favor_precision=True,
        )


def _sections_from_text(text: str) -> list[tuple[str, str]]:
    paragraphs = [part.strip() for part in re.split(r"\n{2,}", text) if part.strip()]
    return [("", paragraph) for paragraph in paragraphs]


def _fallback_sections(raw_html: str) -> list[tuple[str, str]]:
    parser = _ReadableHTMLParser()
    parser.feed(html.unescape(raw_html))
    return parser.finish()
