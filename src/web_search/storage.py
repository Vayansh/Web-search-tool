from __future__ import annotations

import hashlib
import math
from datetime import datetime, timedelta, timezone
from typing import Protocol

from .models import EvidenceChunk
from .ranking import tokenize


class EvidenceStore(Protocol):
    async def add(self, chunks: list[EvidenceChunk]) -> None: ...

    async def search(
        self, session_id: str, query: str, limit: int
    ) -> list[EvidenceChunk]: ...

    async def delete_session(self, session_id: str) -> None: ...


class MemoryEvidenceStore:
    def __init__(self) -> None:
        self._chunks: list[EvidenceChunk] = []

    async def add(self, chunks: list[EvidenceChunk]) -> None:
        self._chunks.extend(chunks)

    async def search(
        self, session_id: str, query: str, limit: int
    ) -> list[EvidenceChunk]:
        query_terms = set(tokenize(query))
        candidates = [item for item in self._chunks if item.session_id == session_id]
        candidates.sort(
            key=lambda item: (
                item.relevance_score
                + 0.25 * item.credibility_score
                + 0.25
                * len(query_terms & set(tokenize(item.text)))
                / max(1, len(query_terms))
            ),
            reverse=True,
        )
        return candidates[:limit]

    async def delete_session(self, session_id: str) -> None:
        self._chunks = [item for item in self._chunks if item.session_id != session_id]


def _hash_embedding(text: str, size: int = 384) -> list[float]:
    vector = [0.0] * size
    for token in tokenize(text):
        digest = hashlib.blake2b(token.encode(), digest_size=8).digest()
        number = int.from_bytes(digest, "big")
        index = number % size
        vector[index] += -1.0 if number & 1 else 1.0
    norm = math.sqrt(sum(value * value for value in vector)) or 1.0
    return [value / norm for value in vector]


class QdrantEvidenceStore:
    VECTOR_SIZE = 384

    def __init__(self, url: str, collection: str, ttl_hours: int = 24) -> None:
        try:
            from qdrant_client import AsyncQdrantClient
        except ImportError as exc:
            raise RuntimeError(
                "Qdrant storage requires: pip install 'local-web-search[qdrant]'"
            ) from exc
        self.client = AsyncQdrantClient(url=url)
        self.collection = collection
        self.ttl_hours = ttl_hours
        self._ready = False

    async def _ensure_collection(self) -> None:
        if self._ready:
            return
        from qdrant_client.models import Distance, VectorParams

        if not await self.client.collection_exists(self.collection):
            await self.client.create_collection(
                self.collection,
                vectors_config=VectorParams(size=self.VECTOR_SIZE, distance=Distance.COSINE),
            )
        self._ready = True

    async def add(self, chunks: list[EvidenceChunk]) -> None:
        if not chunks:
            return
        from qdrant_client.models import PointStruct

        await self._ensure_collection()
        points = []
        for chunk in chunks:
            identity = hashlib.sha256(
                f"{chunk.session_id}|{chunk.url}|{chunk.text}".encode()
            ).hexdigest()
            points.append(
                PointStruct(
                    id=identity,
                    vector=_hash_embedding(chunk.text),
                    payload=chunk.to_dict(),
                )
            )
        await self.client.upsert(collection_name=self.collection, points=points)

    async def search(
        self, session_id: str, query: str, limit: int
    ) -> list[EvidenceChunk]:
        from qdrant_client.models import FieldCondition, Filter, MatchValue

        await self._ensure_collection()
        response = await self.client.query_points(
            collection_name=self.collection,
            query=_hash_embedding(query),
            query_filter=Filter(
                must=[
                    FieldCondition(
                        key="session_id",
                        match=MatchValue(value=session_id),
                    )
                ]
            ),
            limit=limit,
            with_payload=True,
        )
        chunks = []
        for point in response.points:
            payload = dict(point.payload or {})
            allowed = EvidenceChunk.__dataclass_fields__.keys()
            chunks.append(EvidenceChunk(**{key: payload[key] for key in allowed if key in payload}))
        return chunks

    async def delete_session(self, session_id: str) -> None:
        from qdrant_client.models import FieldCondition, Filter, FilterSelector, MatchValue

        await self._ensure_collection()
        await self.client.delete(
            collection_name=self.collection,
            points_selector=FilterSelector(
                filter=Filter(
                    must=[
                        FieldCondition(
                            key="session_id",
                            match=MatchValue(value=session_id),
                        )
                    ]
                )
            ),
        )

    async def cleanup_expired(self) -> None:
        from qdrant_client.models import DatetimeRange, FieldCondition, Filter, FilterSelector

        await self._ensure_collection()
        cutoff = datetime.now(timezone.utc) - timedelta(hours=self.ttl_hours)
        await self.client.delete(
            collection_name=self.collection,
            points_selector=FilterSelector(
                filter=Filter(
                    must=[
                        FieldCondition(
                            key="timestamp",
                            range=DatetimeRange(lt=cutoff),
                        )
                    ]
                )
            ),
        )


def create_store(kind: str, qdrant_url: str, collection: str, ttl_hours: int) -> EvidenceStore:
    if kind == "memory":
        return MemoryEvidenceStore()
    if kind == "qdrant":
        return QdrantEvidenceStore(qdrant_url, collection, ttl_hours)
    raise ValueError("WEB_SEARCH_STORE must be 'memory' or 'qdrant'")

