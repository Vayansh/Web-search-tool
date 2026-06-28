import asyncio

from web_search.config import Settings
from web_search.research import WebResearchTool
from web_search.searxng import _query_variants


class FakeSearchResponse:
    def raise_for_status(self):
        return None

    def json(self):
        return {
            "results": [
                {
                    "title": "Official SearXNG docs",
                    "url": "https://docs.example.org/searxng",
                    "content": "SearXNG JSON API search parameters and configuration",
                    "engine": "docs",
                    "score": 1.0,
                },
                {
                    "title": "SearXNG source repository",
                    "url": "https://github.com/example/searxng",
                    "content": "Source code and JSON output configuration",
                    "engine": "github",
                    "score": 0.5,
                },
            ]
        }


class FakePageResponse:
    status_code = 200
    headers = {"content-type": "text/html; charset=utf-8"}
    encoding = "utf-8"

    def __init__(self, url):
        self.url = url

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    def raise_for_status(self):
        return None

    async def aiter_bytes(self):
        html = """
        <html><body><h1>JSON API</h1>
        <p>SearXNG accepts q, format, categories, language, safesearch,
        pageno, and time_range parameters for JSON search requests.</p>
        <p>The format parameter must be enabled in settings.yml.</p>
        </body></html>
        """
        yield html.encode()


class FakeClient:
    async def get(self, *_args, **_kwargs):
        return FakeSearchResponse()

    def stream(self, _method, url, **_kwargs):
        return FakePageResponse(url)


def test_research_orchestration_end_to_end():
    async def scenario():
        settings = Settings(
            allow_private_urls=True,
            min_extracted_characters=40,
        )
        fake = FakeClient()
        tool = WebResearchTool(
            settings=settings,
            search_client=fake,
            fetch_client=fake,
        )
        tool.extractor._trafilatura_text = lambda *_: None
        report = await tool.research(
            "What parameters does the SearXNG JSON API accept?",
            mode="standard",
            session_id="test-session",
        )
        assert report.queries_used
        assert len(report.search_results) == 2
        assert report.evidence
        assert report.evidence[0].session_id == "test-session"
        assert "format" in report.evidence[0].text
        assert report.source_summary["primary_source_domains"]
        assert report.source_summary["quality_counts"]["official"] >= 1

    asyncio.run(scenario())


def test_broad_money_query_gets_focused_variant():
    variants = _query_variants("Money making idea 2026")
    assert variants == [
        "Money making idea 2026",
        "profitable small business ideas side hustles 2026",
    ]
