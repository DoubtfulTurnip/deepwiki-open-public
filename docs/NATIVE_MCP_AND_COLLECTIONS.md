# Native MCP and documentation collections

Open DeepWiki exposes a native MCP server from the same backend process and can index external documentation either by itself or alongside a repository.

## Configure in the UI

Open **Collections & MCP** from the home page (or visit `/settings`). The page lets an administrator:

- enable or disable the MCP endpoint;
- allow or deny anonymous read-only MCP access;
- configure request-size, Host, and browser Origin restrictions;
- generate read or write API keys (the plaintext key is shown once and only its SHA-256 hash is persisted);
- create a standalone documentation collection or attach documentation to a GitHub, GitLab, Bitbucket, or local repository;
- set crawl page/depth limits, refresh snapshots, build the combined retrieval index, and generate a wiki from the collection.

Settings, collection metadata, source snapshots, and collection workspaces are persisted under the existing AdalFlow data root, so the standard `~/.adalflow` Docker volume also preserves them.

## Connect an MCP client

Use the backend Streamable HTTP URL:

```text
http://localhost:8001/mcp/
```

For authenticated access, send either `Authorization: Bearer <key>` or `X-API-Key: <key>`. Read keys can invoke query tools; write keys can also create, ingest, index, and delete collections.

When `DEEPWIKI_AUTH_MODE=true`, administrative REST mutations on the settings page also require `DEEPWIKI_AUTH_CODE`; enter it in the page's authorization-code field. It is retained only in browser session storage.

The compatibility tools retain the external bridge's names: `list_processed_repositories`, `get_generated_wiki`, and `ask_deepwiki`.

Native collection tools add `list_collections`, `get_collection`, `create_collection`, `add_documentation_source`, `ingest_collection_documentation`, `index_collection`, `ask_collection`, `generate_collection_wiki`, `get_collection_wiki`, and `delete_collection`.

For bootstrapping keys without the UI, set comma-separated `DEEPWIKI_MCP_READ_KEYS` or `DEEPWIKI_MCP_WRITE_KEYS` before the first settings file is saved. Configure reverse-proxy hostnames on the settings page before routing traffic to `/mcp/`.

## Website ingestion behavior

The ingester prefers `llms.txt`, follows nested `llms.txt` indexes, then falls back to `sitemap.xml` or a bounded HTML crawl. It stores normalized UTF-8 Markdown snapshots with the canonical source URL, content type, validators, and content hash.

For SSRF safety it accepts only HTTPS port 443, rejects credentials and non-public DNS results, validates every redirect, stays on the original origin and documentation path, disables environment proxies, and enforces per-response and total byte limits.
