from web_search.models import SearchResult
from web_search.quality import canonicalize_url, clean_and_rank_results


def test_canonicalize_removes_tracking_parameters():
    url = canonicalize_url(
        "https://Example.com/docs/?utm_source=newsletter&version=2#intro"
    )
    assert url == "https://example.com/docs?version=2"


def test_filtering_removes_ads_duplicates_and_low_value_domains():
    results = [
        SearchResult("Python docs", "https://docs.python.org/3/", "Python language", search_rank=0),
        SearchResult("Duplicate", "https://docs.python.org/3/?utm_source=x", "", search_rank=1),
        SearchResult("Sponsored Python", "https://example.com/ad", "", search_rank=2),
        SearchResult("Pin", "https://pinterest.com/pin/123", "", search_rank=3),
    ]
    cleaned = clean_and_rank_results(results, "Python language documentation", 10)
    assert len(cleaned) == 1
    assert cleaned[0].url == "https://docs.python.org/3"
    assert cleaned[0].source_type == "official_docs"


def test_official_government_result_beats_wikipedia():
    results = [
        SearchResult(
            "President of Russia - Wikipedia",
            "https://en.wikipedia.org/wiki/President_of_Russia",
            "The president is the head of state.",
            search_rank=0,
            provider_score=1.0,
            engine_count=2,
        ),
        SearchResult(
            "President of Russia",
            "https://en.kremlin.ru/",
            "Official website of the President of Russia Vladimir Putin.",
            search_rank=1,
            provider_score=0.8,
            engine_count=2,
        ),
    ]
    cleaned = clean_and_rank_results(results, "President of Russia", 10)
    assert cleaned[0].url == "https://en.kremlin.ru/"
    assert cleaned[0].source_type == "government"


def test_business_idea_result_beats_generic_money_page():
    results = [
        SearchResult(
            "MSN Money",
            "https://www.msn.com/money",
            "Stock market quotes and financial news.",
            search_rank=0,
            provider_score=1.0,
        ),
        SearchResult(
            "73 Small Business Ideas to Start in 2026",
            "https://www.entrepreneur.com/business-ideas",
            "Profitable small businesses and ideas for entrepreneurs in 2026.",
            search_rank=1,
            provider_score=1.0,
        ),
    ]
    cleaned = clean_and_rank_results(results, "Money making idea 2026", 10)
    assert cleaned[0].url == "https://www.entrepreneur.com/business-ideas"
