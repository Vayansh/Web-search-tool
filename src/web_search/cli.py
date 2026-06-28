from __future__ import annotations

import argparse
import asyncio
import json
import os

from .config import Settings
from .research import WebResearchTool


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="web-search")
    subcommands = parser.add_subparsers(dest="command", required=True)

    search = subcommands.add_parser("search", help="Return cleaned SearXNG results")
    search.add_argument("query")
    search.add_argument("--limit", type=int, default=10)
    search.add_argument("--category")
    search.add_argument("--freshness", choices=["day", "week", "month", "year"])
    search.add_argument("--source-policy", choices=["any", "primary"], default="any")

    research = subcommands.add_parser(
        "research", help="Search, fetch, extract, and rank evidence"
    )
    research.add_argument("query")
    research.add_argument("--mode", choices=["fast", "standard", "deep"], default="standard")
    research.add_argument("--session-id")
    research.add_argument("--category")
    research.add_argument("--freshness", choices=["day", "week", "month", "year"])
    research.add_argument("--source-policy", choices=["any", "primary"], default="any")
    research.add_argument("--require-cross-check", action="store_true")

    serve = subcommands.add_parser("serve", help="Run the HTTP API")
    serve.add_argument(
        "--host", default=os.getenv("WEB_SEARCH_API_HOST", "127.0.0.1")
    )
    serve.add_argument(
        "--port", type=int, default=int(os.getenv("WEB_SEARCH_API_PORT", "8090"))
    )
    return parser


async def _run(args: argparse.Namespace) -> None:
    tool = WebResearchTool(Settings.from_env())
    if args.command == "search":
        from .searxng import SearxNGClient

        async with SearxNGClient(tool.settings) as client:
            results = await client.search(
                args.query,
                args.limit,
                args.category,
                args.freshness,
                args.source_policy,
            )
            payload = {
                "query": args.query,
                "queries_used": client.queries_used,
                "results": [item.to_dict() for item in results],
                "warnings": client.warnings,
                "diagnostics": client.diagnostics,
            }
    else:
        report = await tool.research(
            args.query,
            args.mode,
            args.session_id,
            args.category,
            args.freshness,
            args.source_policy,
            args.require_cross_check,
        )
        payload = report.to_dict()
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def main() -> None:
    args = build_parser().parse_args()
    if args.command == "serve":
        try:
            import uvicorn
        except ImportError as exc:
            raise SystemExit("Install API dependencies with: pip install '.[api]'") from exc
        uvicorn.run(
            "web_search.api:app",
            host=args.host,
            port=args.port,
            reload=False,
        )
        return
    asyncio.run(_run(args))


if __name__ == "__main__":
    main()
