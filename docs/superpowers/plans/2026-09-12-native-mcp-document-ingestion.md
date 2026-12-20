# Native MCP and Documentation Ingestion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add persistent standalone/attached documentation collections and expose them through authenticated native MCP and REST interfaces.

**Architecture:** Collection manifests and normalized source snapshots live under the existing DeepWiki data root. A bounded website ingester discovers `llms.txt`, sitemap, or same-origin HTML pages and writes a composite local workspace that reuses the existing RAG and wiki pipelines. A stateless FastMCP application is mounted at `/mcp` and calls shared collection services used by REST routes.

**Tech Stack:** Python 3.11+, FastAPI, Pydantic 2, httpx, BeautifulSoup 4, MCP Python SDK 1.30, AdalFlow, pytest.

**Spec:** `docs/superpowers/specs/2026-09-12-native-mcp-document-ingestion-design.md`

## Global Constraints

- Existing repository-only endpoints and caches remain compatible.
- Website fetches default to HTTPS, remain same-origin, reject non-public addresses, validate redirects, and use bounded page/byte/time limits.
- MCP requires a bearer API key; read and write scopes are distinct.
- Long-running indexing and generation operations reuse existing task behavior.
- No secrets or upstream response bodies appear in returned errors or logs.
- Do not commit or push until the user explicitly authorizes those actions.

---

### Task 1: Collection models and atomic persistence

**Files:**
- Create: `api/schemas/collections.py`
- Create: `api/services/collections/store.py`
- Modify: `api/schemas/__init__.py`
- Test: `tests/backend/services/test_collection_store.py`

**Interfaces:**
- Produces `Collection`, `RepositorySource`, `DocumentationSource`, `CollectionStore`, `CollectionNotFound`, and `collection_workspace(collection_id)`.
- Manifests serialize as `collections/<id>/collection.json`; snapshots and workspaces remain inside the same validated collection directory.

- [ ] Write tests proving slug validation, standalone and attached source models, atomic save/load/list, duplicate rejection, path confinement, and deletion.
- [ ] Run `uv run --project api pytest tests/backend/services/test_collection_store.py -q` and verify expected missing-module failures.
- [ ] Implement Pydantic models with `extra='forbid'`, generated UUID identifiers, UTC timestamps, and safe relative source identifiers.
- [ ] Implement atomic JSON persistence using a same-directory temporary file plus `os.replace`, with all resolved paths confined below `deepwiki_root()/collections`.
- [ ] Re-run the focused tests and verify they pass.
- [ ] Review checkpoint; do not commit without explicit user authorization.

### Task 2: Safe website discovery and snapshot creation

**Files:**
- Create: `api/services/collections/web.py`
- Create: `api/services/collections/ingest.py`
- Test: `tests/backend/services/test_web_ingestion.py`
- Modify: `api/pyproject.toml`
- Modify: `uv.lock`
- Modify: `api/poetry.lock`

**Interfaces:**
- Produces `WebIngestionPolicy`, `NormalizedDocument`, `validate_public_url(url)`, and `ingest_documentation_source(source, destination, policy)`.
- Discovery order is explicit `llms.txt`, same-origin `/llms.txt`, sitemap, then bounded HTML crawl.

- [ ] Write async tests with `httpx.MockTransport` for llms.txt Markdown links, sitemap fallback, HTML fallback, canonical URL deduplication, conditional headers, and preserved source URLs.
- [ ] Write security tests rejecting credentials in URLs, non-HTTPS URLs, private/loopback/link-local/multicast resolutions, cross-origin redirects, oversized responses, disallowed media types, crawl loops, and page-limit overflow.
- [ ] Run focused tests and verify failures come from missing ingestion behavior.
- [ ] Add explicit `httpx`, `beautifulsoup4`, and `mcp==1.30.0` dependencies and refresh lockfiles.
- [ ] Implement raw httpx streaming with `trust_env=False`, manual redirect validation, DNS resolution checks before every request, byte limits while streaming, and sanitized exceptions.
- [ ] Implement deterministic Markdown filenames containing a source header with canonical URL and content hash; atomically swap successful snapshots.
- [ ] Re-run focused tests and dependency checks.
- [ ] Review checkpoint; do not commit without explicit user authorization.

### Task 3: Collection service, composite workspace, and REST API

**Files:**
- Create: `api/services/collections/service.py`
- Create: `api/services/collections/__init__.py`
- Create: `api/routers/collections.py`
- Modify: `api/routers/__init__.py`
- Modify: `api/main.py`
- Test: `tests/backend/routers/test_collections_api.py`

**Interfaces:**
- Produces `CollectionService.create`, `add_repository`, `add_documentation`, `remove_source`, `ingest`, `index`, `refresh`, `delete`, and `to_wiki_request`.
- REST endpoints live below `/api/collections` and return secret-free models.

- [ ] Write API tests for standalone and attached collections, source updates, ingest/refresh, index submission, wiki submission, status, validation errors, and deletion.
- [ ] Run the focused API tests and verify expected 404/missing-route failures.
- [ ] Implement composite workspaces with repository material under `repository/` and normalized documentation under `documentation/<source-id>/`; never copy `.git` or credentials.
- [ ] Reuse `RAG.aprepare_retriever` on the collection workspace and existing wiki tasks with `type='local'` and `repo_url=<workspace>`.
- [ ] Implement REST routes as thin calls into `CollectionService`.
- [ ] Re-run focused and existing wiki-task tests.
- [ ] Review checkpoint; do not commit without explicit user authorization.

### Task 4: Native authenticated MCP server

**Files:**
- Create: `api/mcp_server/auth.py`
- Create: `api/mcp_server/server.py`
- Create: `api/mcp_server/__init__.py`
- Modify: `api/main.py`
- Test: `tests/backend/mcp/test_native_mcp.py`

**Interfaces:**
- Produces stateless Streamable HTTP ASGI app mounted at `/mcp`.
- Reads `DEEPWIKI_MCP_READ_KEYS` and `DEEPWIKI_MCP_WRITE_KEYS` as comma-separated bearer keys; disabled unless at least one key exists.
- Compatibility tools retain `list_processed_repositories`, `get_generated_wiki`, and `ask_deepwiki` names and inputs.

- [ ] Write in-process MCP tests for initialize, tool listing, absent/invalid bearer rejection, read-key write denial, write-key access, tool annotations, and redacted failures.
- [ ] Write compatibility tests comparing the three legacy tool result shapes with current bridge behavior.
- [ ] Run focused tests and verify missing endpoint/tool failures.
- [ ] Implement a raw ASGI bearer middleware and request-scoped authorization context; avoid `BaseHTTPMiddleware` so Streamable HTTP is not broken.
- [ ] Register compatibility, collection read, and collection write tools; long operations return task/status objects.
- [ ] Compose the MCP session-manager lifespan with the FastAPI lifespan and mount the app so the public URL is exactly `/mcp`.
- [ ] Re-run MCP, API, and lifespan tests.
- [ ] Review checkpoint; do not commit without explicit user authorization.

### Task 5: Operational documentation and configuration

**Files:**
- Modify: `README.md`
- Modify: `docker-compose.yml`
- Modify: `.env.example` if present, otherwise document variables only in `README.md`
- Test: `tests/backend/mcp/test_native_mcp.py`

**Interfaces:**
- Documents endpoint, key scopes, collection examples, crawl controls, bridge migration, and AgentGateway upstream URL.

- [ ] Add tests for disabled-by-default configuration and malformed/duplicate key handling.
- [ ] Document safe key generation and environment variables without adding example secrets.
- [ ] Add non-secret Compose pass-through variables for MCP enablement, keys, crawl limits, and allowed origins.
- [ ] Document keeping the external bridge during migration and later switching AgentGateway to `http://deepwiki:8001/mcp` only after verification.
- [ ] Run configuration tests plus `docker compose config` with placeholder environment values.
- [ ] Review checkpoint; do not commit without explicit user authorization.

### Task 6: End-to-end backend verification

**Files:**
- Test: `tests/integration/test_collection_mcp_integration.py`

**Interfaces:**
- Exercises a documentation-only collection and a repository-attached collection through REST and MCP.

- [ ] Build an in-process documentation site exposing llms.txt and Markdown pages.
- [ ] Ingest it, verify snapshots and original URL metadata, and exercise MCP list/get/refresh tools.
- [ ] Patch embedding/generation boundaries deterministically and verify index/wiki task requests use the composite workspace.
- [ ] Run the integration test, the full backend suite, and static import checks.
- [ ] Review checkpoint; do not commit without explicit user authorization.
