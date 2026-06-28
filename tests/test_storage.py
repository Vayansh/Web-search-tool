import asyncio

from web_search.models import EvidenceChunk
from web_search.storage import MemoryEvidenceStore


def test_memory_store_is_session_scoped():
    async def scenario():
        store = MemoryEvidenceStore()
        await store.add(
            [
                EvidenceChunk(
                    text="SearXNG supports JSON search output.",
                    url="https://docs.example/a",
                    title="A",
                    session_id="one",
                    relevance_score=0.8,
                ),
                EvidenceChunk(
                    text="Unrelated content.",
                    url="https://docs.example/b",
                    title="B",
                    session_id="two",
                    relevance_score=0.9,
                ),
            ]
        )
        found = await store.search("one", "SearXNG JSON", 5)
        assert len(found) == 1
        assert found[0].session_id == "one"
        await store.delete_session("one")
        assert await store.search("one", "SearXNG", 5) == []

    asyncio.run(scenario())

