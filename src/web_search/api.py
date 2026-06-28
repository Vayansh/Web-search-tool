from __future__ import annotations

from typing import Literal

try:
    from fastapi import FastAPI, HTTPException
    from pydantic import BaseModel, Field
except ImportError as exc:
    raise RuntimeError(
        "API dependencies are missing. Install with: pip install '.[api]'"
    ) from exc

from .config import Settings
from .research import WebResearchTool


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    max_results: int = Field(default=10, ge=1, le=20)
    category: str | None = None
    freshness: Literal["day", "week", "month", "year"] | None = None
    source_policy: Literal["any", "primary"] = "any"


class ResearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    mode: Literal["fast", "standard", "deep"] = "standard"
    session_id: str | None = Field(default=None, max_length=128)
    category: str | None = None
    freshness: Literal["day", "week", "month", "year"] | None = None
    source_policy: Literal["any", "primary"] = "any"
    require_cross_check: bool = False


def _http_error(exc: Exception) -> HTTPException:
    return HTTPException(
        status_code=502,
        detail={
            "error_type": exc.__class__.__name__,
            "message": str(exc),
        },
    )


def create_app() -> FastAPI:
    app = FastAPI(
        title="Local Web Search",
        version="0.1.0",
        description="SearXNG-backed search and bounded evidence extraction.",
    )
    tool = WebResearchTool(Settings.from_env())

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/v1/search")
    async def search(request: SearchRequest):
        try:
            from .searxng import SearxNGClient

            async with SearxNGClient(tool.settings) as client:
                results = await client.search(
                    request.query,
                    request.max_results,
                    request.category,
                    request.freshness,
                    request.source_policy,
                )
                return {
                    "query": request.query,
                    "queries_used": client.queries_used,
                    "results": [item.to_dict() for item in results],
                    "warnings": client.warnings,
                    "diagnostics": client.diagnostics,
                }
        except Exception as exc:
            raise _http_error(exc) from exc

    @app.post("/v1/research")
    async def research(request: ResearchRequest):
        try:
            report = await tool.research(
                request.query,
                request.mode,
                request.session_id,
                request.category,
                request.freshness,
                request.source_policy,
                request.require_cross_check,
            )
            return report.to_dict()
        except Exception as exc:
            raise _http_error(exc) from exc

    @app.delete("/v1/sessions/{session_id}")
    async def delete_session(session_id: str) -> dict[str, str]:
        await tool.store.delete_session(session_id)
        return {"status": "deleted", "session_id": session_id}

    return app


app = create_app()
