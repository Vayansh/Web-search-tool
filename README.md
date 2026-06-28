# Local Web Search Tool

A bounded web-research service built from the plan in
`../../README_searxng_web_search_tool.md`.

It provides:

- self-hosted SearXNG search;
- ad, tracking, duplicate, low-value-domain, and domain-diversity filtering;
- source-type, source-quality, freshness, credibility, and confidence scoring;
- optional primary-source filtering and cross-check requirements for agents;
- HTTPX fetching with redirect, response-size, content-type, and SSRF controls;
- Trafilatura extraction with a dependency-free HTML fallback;
- heading-aware chunks and lexical relevance ranking;
- fast, standard, and deep research budgets;
- session-scoped in-memory storage or optional temporary Qdrant storage;
- CLI and FastAPI interfaces.

## Quick start

Requirements: Docker, Docker Compose, and Python 3.11 or 3.12.

```bash
cd tools/web-search
cp .env.example .env

# Change searxng/settings.yml -> server.secret_key before exposing the service.
docker compose up -d searxng

python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[api,dev]"

web-search search "SearXNG JSON API documentation"
web-search research "How should a local assistant rank web evidence?" --mode standard
web-search serve
```

The API is then available at `http://127.0.0.1:8090`:

```bash
curl http://127.0.0.1:8090/health

curl -X POST http://127.0.0.1:8090/v1/search \
  -H 'Content-Type: application/json' \
  -d '{"query":"Python 3.12 documentation","max_results":5,"source_policy":"primary"}'

curl -X POST http://127.0.0.1:8090/v1/research \
  -H 'Content-Type: application/json' \
  -d '{"query":"What are the SearXNG JSON API parameters?","mode":"standard","require_cross_check":true}'
```

Interactive API documentation is at `http://127.0.0.1:8090/docs`.

## Research modes

| Mode | Total budget | Search rounds | Queries | Pages | Chunks/page |
|---|---:|---:|---:|---:|---:|
| `fast` | 5 s | 1 | 1 | 1 | 2 |
| `standard` | 20 s | 1 | 2 | 3 | 3 |
| `deep` | 75 s | 3 | 5 | 10 | 5 |

## Qdrant mode

The default in-memory store is temporary and requires no extra service. To use
the separate `temporary_web_research` Qdrant collection:

```bash
docker compose --profile qdrant up -d
pip install -e ".[all]"
export WEB_SEARCH_STORE=qdrant
```

Qdrant retrieval uses a deterministic 384-dimensional feature-hashing vector.
This keeps the tool local and model-independent. Replace `_hash_embedding()` in
`src/web_search/storage.py` with your Ollama or sentence-transformers embedding
adapter when semantic retrieval is ready.

Delete a completed session explicitly:

```bash
curl -X DELETE http://127.0.0.1:8090/v1/sessions/SESSION_ID
```

The Qdrant store also exposes `cleanup_expired()` for scheduled TTL cleanup.

## Configuration

All runtime options are environment variables:

| Variable | Default |
|---|---|
| `SEARXNG_URL` | `http://localhost:8080/search` |
| `SEARXNG_ENGINES` | `duckduckgo` |
| `SEARXNG_FALLBACK_ENGINES` | `google,bing` |
| `WEB_SEARCH_LANGUAGE` | `en` |
| `WEB_SEARCH_SAFESEARCH` | `1` |
| `WEB_SEARCH_SEARCH_TIMEOUT` | `5` |
| `WEB_SEARCH_FETCH_TIMEOUT` | `10` |
| `WEB_SEARCH_FLARESOLVERR_ENABLED` | `true` |
| `WEB_SEARCH_FLARESOLVERR_URL` | `http://localhost:8191/v1` |
| `WEB_SEARCH_FLARESOLVERR_TIMEOUT` | `45` |
| `WEB_SEARCH_MAX_RESPONSE_BYTES` | `5000000` |
| `WEB_SEARCH_ALLOW_PRIVATE_URLS` | `false` |
| `WEB_SEARCH_STORE` | `memory` |
| `QDRANT_URL` | `http://localhost:6333` |
| `QDRANT_COLLECTION` | `temporary_web_research` |

Private and local page targets are blocked by default. This does not block the
configured local SearXNG server; it applies only to URLs returned as pages to
fetch. Set `WEB_SEARCH_ALLOW_PRIVATE_URLS=true` only in a trusted network.

## Controller integration

Use `POST /v1/search` when the model only needs result snippets. Use
`POST /v1/research` when it needs fetched and ranked evidence. The research
response includes `queries_used`, cleaned `search_results`, evidence chunks,
confidence, stop status, warnings, a `source_summary`, and a `session_id`.

The tool deliberately returns evidence rather than generating a final answer.
Your controller or reasoning model remains responsible for citing sources,
resolving conflicts, and composing the user-facing response.

Each search result includes agent-readable metadata:

- `source_type`: broad class such as `government`, `official_docs`, `research`,
  `github`, `community`, or `web`;
- `source_quality`: normalized quality label such as `official`, `academic`,
  `primary`, `user_generated`, or `secondary`;
- `is_primary_source`: whether the source is suitable for primary-source-first
  workflows;
- `freshness_score`: a normalized score when a parseable publish date exists;
- `result_confidence`: a combined quality, relevance, agreement, and freshness
  signal.

Set `source_policy` to `primary` on search or research requests to remove
secondary results before ranking. Set `require_cross_check` on research requests
to mark `enough_evidence=false` unless evidence includes at least two primary
source domains. The response `source_summary` reports evidence domains, primary
source domains, quality counts, and whether that cross-check passed.

Search responses include `warnings` and structured `diagnostics`. If SearXNG
reports a timeout, rate limit, verification block, parser error, or network
error, the CLI/API exposes it instead of presenting an unexplained empty result
list. API transport failures are returned with a structured `detail` object that
includes `error_type` and `message`. Search responses also include
`queries_used`; broad queries may receive one bounded rewrite to improve recall.

DuckDuckGo is the default primary engine. Google and Bing are enabled in the
bundled SearXNG settings but used by the Python client only as fallback engines
when the primary engine returns no results. If DuckDuckGo hits CAPTCHA/human
verification or times out, the response diagnostics will show that before any
fallback results.

FlareSolverr is included as a local Docker service and is tried before
Google/Bing fallback when DuckDuckGo fails with verification, timeout, or
network diagnostics. It can help with browser-style anti-bot challenges, but it
cannot guarantee bypassing every provider-specific CAPTCHA.

The compose file uses Docker Hub's `flaresolverr/flaresolverr:latest` image.
FlareSolverr also publishes to GitHub Container Registry, but Docker Hub avoids
local DNS failures against `ghcr.io` on some networks.

## Tests

```bash
pip install -e ".[dev]"
pytest
```
