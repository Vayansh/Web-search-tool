from __future__ import annotations

import asyncio
import ipaddress
import socket
from time import monotonic
from typing import Any
from urllib.parse import urljoin, urlsplit

from .config import Settings
from .models import FetchedPage


class FetchError(RuntimeError):
    pass


def _is_public_ip(value: str) -> bool:
    ip = ipaddress.ip_address(value)
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


async def validate_public_url(url: str, allow_private: bool = False) -> None:
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise FetchError("Only absolute HTTP(S) URLs are supported")
    if parsed.username or parsed.password:
        raise FetchError("URLs containing credentials are not allowed")
    if allow_private:
        return

    try:
        addresses = await asyncio.to_thread(
            socket.getaddrinfo,
            parsed.hostname,
            parsed.port or (443 if parsed.scheme == "https" else 80),
            type=socket.SOCK_STREAM,
        )
    except socket.gaierror as exc:
        raise FetchError(f"Could not resolve host: {parsed.hostname}") from exc
    if not addresses or any(not _is_public_ip(item[4][0]) for item in addresses):
        raise FetchError("Private, local, or reserved network targets are blocked")


class PageFetcher:
    def __init__(self, settings: Settings, client: Any | None = None) -> None:
        self.settings = settings
        self._client = client
        self._owns_client = client is None

    async def __aenter__(self) -> "PageFetcher":
        if self._client is None:
            import httpx

            self._client = httpx.AsyncClient(
                timeout=self.settings.fetch_timeout_seconds,
                headers={
                    "User-Agent": self.settings.user_agent,
                    "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.1",
                },
                follow_redirects=False,
            )
        return self

    async def __aexit__(self, *_: object) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    async def fetch(self, url: str, timeout_seconds: int | None = None) -> FetchedPage:
        if self._client is None:
            raise RuntimeError("Use PageFetcher as an async context manager")

        current_url = url
        start = monotonic()
        for _ in range(6):
            await validate_public_url(current_url, self.settings.allow_private_urls)
            try:
                async with self._client.stream(
                    "GET",
                    current_url,
                    timeout=timeout_seconds or self.settings.fetch_timeout_seconds,
                ) as response:
                    if response.status_code in {301, 302, 303, 307, 308}:
                        location = response.headers.get("location")
                        if not location:
                            raise FetchError("Redirect response did not include a location")
                        current_url = urljoin(current_url, location)
                        continue
                    response.raise_for_status()
                    content_type = response.headers.get("content-type", "").lower()
                    if not any(
                        allowed in content_type
                        for allowed in ("text/html", "application/xhtml+xml", "text/plain")
                    ):
                        raise FetchError(f"Unsupported content type: {content_type or 'unknown'}")

                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > self.settings.max_response_bytes:
                            raise FetchError("Page exceeded maximum response size")
                    encoding = response.encoding or "utf-8"
                    html = bytes(body).decode(encoding, errors="replace")
                    return FetchedPage(
                        url=url,
                        final_url=str(response.url),
                        status_code=response.status_code,
                        content_type=content_type,
                        html=html,
                        elapsed_seconds=monotonic() - start,
                    )
            except FetchError:
                raise
            except Exception as exc:
                raise FetchError(f"Page fetch failed: {exc}") from exc
        raise FetchError("Too many redirects")

