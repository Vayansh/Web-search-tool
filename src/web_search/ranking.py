from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_+#.-]*", re.IGNORECASE)


@dataclass(slots=True)
class RankedText:
    text: str
    heading: str | None
    score: float = 0.0


def tokenize(text: str) -> list[str]:
    return [token.lower() for token in TOKEN_RE.findall(text)]


def chunk_sections(
    sections: list[tuple[str, str]],
    target_words: int = 450,
    overlap_words: int = 60,
) -> list[RankedText]:
    chunks: list[RankedText] = []
    for heading, section in sections:
        words = section.split()
        if not words:
            continue
        if len(words) <= target_words:
            chunks.append(RankedText(section.strip(), heading or None))
            continue
        step = max(1, target_words - overlap_words)
        for start in range(0, len(words), step):
            piece = words[start : start + target_words]
            if len(piece) < 80 and chunks:
                break
            chunks.append(RankedText(" ".join(piece), heading or None))
    return chunks


def rank_chunks(query: str, chunks: list[RankedText], limit: int) -> list[RankedText]:
    query_counts = Counter(tokenize(query))
    if not query_counts:
        return chunks[:limit]
    query_terms = set(query_counts)
    document_frequency = Counter(
        term for chunk in chunks for term in set(tokenize(f"{chunk.heading or ''} {chunk.text}"))
    )
    count = max(1, len(chunks))

    for chunk in chunks:
        tokens = tokenize(chunk.text)
        heading_tokens = set(tokenize(chunk.heading or ""))
        token_counts = Counter(tokens)
        weighted_overlap = 0.0
        for term in query_terms:
            if term not in token_counts and term not in heading_tokens:
                continue
            inverse_frequency = math.log((count + 1) / (document_frequency[term] + 1)) + 1
            term_frequency = 1 + math.log(1 + token_counts[term])
            weighted_overlap += inverse_frequency * term_frequency
            if term in heading_tokens:
                weighted_overlap += 0.75
        coverage = len(query_terms & (set(tokens) | heading_tokens)) / len(query_terms)
        length_factor = min(1.0, len(tokens) / 120)
        chunk.score = round(
            min(1.0, 0.55 * coverage + 0.35 * (1 - math.exp(-weighted_overlap / 4)) + 0.1 * length_factor),
            4,
        )
    return sorted(chunks, key=lambda item: item.score, reverse=True)[:limit]

