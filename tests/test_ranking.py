from web_search.ranking import chunk_sections, rank_chunks


def test_relevant_chunk_ranks_first():
    chunks = chunk_sections(
        [
            ("Gardening", "Tomatoes need sun and regular watering. " * 20),
            (
                "API limits",
                "The API rate limit is 100 requests per minute per account. " * 20,
            ),
        ]
    )
    ranked = rank_chunks("What is the API rate limit?", chunks, 2)
    assert ranked[0].heading == "API limits"
    assert ranked[0].score > ranked[1].score


def test_long_sections_are_split():
    chunks = chunk_sections([("Long", "word " * 1000)], target_words=300, overlap_words=50)
    assert len(chunks) >= 3
    assert all(len(chunk.text.split()) <= 300 for chunk in chunks)

