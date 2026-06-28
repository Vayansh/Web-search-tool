from web_search.config import Settings
from web_search.extract import ContentExtractor
from web_search.models import FetchedPage, SearchResult


def test_html_fallback_extracts_and_ranks_content():
    settings = Settings(min_extracted_characters=40)
    extractor = ContentExtractor(settings)
    extractor._trafilatura_text = lambda *_: None
    html = """
    <html><body>
      <nav>Navigation noise</nav>
      <h1>Installation</h1>
      <p>Install the package with pip and configure the SearXNG endpoint.</p>
      <h2>Usage</h2>
      <p>Run the research command to fetch and rank useful evidence from pages.</p>
      <script>secretNoise()</script>
    </body></html>
    """
    page = FetchedPage(
        url="https://example.com/docs",
        final_url="https://example.com/docs",
        status_code=200,
        content_type="text/html",
        html=html,
        elapsed_seconds=0.1,
    )
    result = SearchResult(
        title="Documentation",
        url=page.url,
        source_type="official_docs",
    )
    evidence = extractor.extract(
        page,
        result,
        "How do I install the package?",
        "session",
        "install package",
        1,
        3,
    )
    assert evidence.discarded_reason is None
    assert evidence.chunks
    assert "secretNoise" not in evidence.chunks[0].text

