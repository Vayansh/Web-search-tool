from web_search.flaresolverr import parse_duckduckgo_html
from web_search.searxng import _should_try_flaresolverr


def test_parse_duckduckgo_html_results():
    html = """
    <html><body>
      <div class="result">
        <a class="result__a" href="/l/?uddg=https%3A%2F%2Fexample.com%2Farticle">Example Result</a>
        <a class="result__snippet">Useful search snippet text.</a>
      </div>
    </body></html>
    """

    results = parse_duckduckgo_html(html)

    assert results == [
        {
            "title": "Example Result",
            "url": "https://example.com/article",
            "content": "Useful search snippet text.",
            "engine": "flaresolverr-duckduckgo",
            "engines": ["flaresolverr-duckduckgo"],
            "score": 1.0,
        }
    ]


def test_should_try_flaresolverr_for_duckduckgo_verification():
    assert _should_try_flaresolverr(
        [{"engine": "duckduckgo", "category": "verification", "reason": "CAPTCHA"}]
    )


def test_should_not_try_flaresolverr_for_google_verification():
    assert not _should_try_flaresolverr(
        [{"engine": "google", "category": "verification", "reason": "CAPTCHA"}]
    )
