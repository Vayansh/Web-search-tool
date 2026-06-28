from __future__ import annotations

from html.parser import HTMLParser
from typing import Any
from urllib.parse import parse_qs, quote_plus, unquote, urljoin, urlparse

from .config import Settings


class FlareSolverrClient:
    def __init__(self, settings: Settings, client: Any) -> None:
        self.settings = settings
        self._client = client

    async def search_duckduckgo(self, query: str) -> dict[str, Any]:
        if self._client is None:
            raise RuntimeError("FlareSolverr fallback requires an active HTTP client")

        url = f"https://html.duckduckgo.com/html/?q={quote_plus(query)}"
        response = await self._client.post(
            self.settings.flaresolverr_url,
            json={
                "cmd": "request.get",
                "url": url,
                "maxTimeout": int(self.settings.flaresolverr_timeout_seconds * 1000),
            },
            timeout=self.settings.flaresolverr_timeout_seconds,
        )
        response.raise_for_status()
        payload = response.json()

        if str(payload.get("status", "")).lower() != "ok":
            message = str(payload.get("message") or "FlareSolverr request failed")
            return {
                "results": [],
                "unresponsive_engines": [["flaresolverr-duckduckgo", message]],
            }

        html = str((payload.get("solution") or {}).get("response") or "")
        results = parse_duckduckgo_html(html)
        if _looks_like_verification_page(html):
            return {
                "results": results,
                "unresponsive_engines": [["flaresolverr-duckduckgo", "CAPTCHA"]],
            }
        return {"results": results, "unresponsive_engines": []}


def parse_duckduckgo_html(html: str) -> list[dict[str, Any]]:
    parser = _DuckDuckGoHTMLParser()
    parser.feed(html)
    results = []
    for index, item in enumerate(parser.results):
        url = _normalize_duckduckgo_url(item.get("url", ""))
        title = " ".join(item.get("title", "").split())
        content = " ".join(item.get("content", "").split())
        if not url or not title:
            continue
        results.append(
            {
                "title": title,
                "url": url,
                "content": content,
                "engine": "flaresolverr-duckduckgo",
                "engines": ["flaresolverr-duckduckgo"],
                "score": 1.0 / (index + 1),
            }
        )
    return results


class _DuckDuckGoHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.results: list[dict[str, str]] = []
        self._current: dict[str, str] | None = None
        self._field: str | None = None
        self._link_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_dict = {key: value or "" for key, value in attrs}
        classes = set(attrs_dict.get("class", "").split())

        if tag == "a" and "result__a" in classes:
            self._current = {"title": "", "url": attrs_dict.get("href", ""), "content": ""}
            self._field = "title"
            self._link_depth = 1
            return

        if self._current is not None and tag == "a" and self._field == "title":
            self._link_depth += 1
            return

        if self._current is not None and "result__snippet" in classes:
            self._field = "content"

    def handle_endtag(self, tag: str) -> None:
        if self._current is not None and self._field == "title" and tag == "a":
            self._link_depth -= 1
            if self._link_depth <= 0:
                self._field = None
            return

        if self._current is not None and tag in {"div", "td"}:
            if self._current.get("title") and self._current.get("url"):
                self.results.append(self._current)
                self._current = None
                self._field = None

    def handle_data(self, data: str) -> None:
        if self._current is None or self._field not in {"title", "content"}:
            return
        self._current[self._field] = (
            self._current.get(self._field, "") + " " + data.strip()
        ).strip()


def _normalize_duckduckgo_url(url: str) -> str:
    if not url:
        return ""
    absolute = urljoin("https://html.duckduckgo.com", url)
    parsed = urlparse(absolute)
    if parsed.netloc.endswith("duckduckgo.com") and parsed.path.startswith("/l/"):
        target = parse_qs(parsed.query).get("uddg", [""])[0]
        return unquote(target)
    return absolute


def _looks_like_verification_page(html: str) -> bool:
    lower = html.lower()
    return any(
        marker in lower
        for marker in (
            "captcha",
            "anomaly",
            "verify you are a human",
            "unusual traffic",
            "challenge",
        )
    )
