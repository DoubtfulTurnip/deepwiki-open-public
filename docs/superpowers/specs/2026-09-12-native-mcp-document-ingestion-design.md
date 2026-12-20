# Native MCP and Documentation Ingestion Design

## Summary

DeepWiki Open will gain a native Streamable HTTP MCP endpoint, scoped write operations, and a reusable knowledge-collection model. A collection may contain a repository plus attached documentation, or documentation sources without a repository. The same application services will power the web UI, REST API, and MCP tools.

This change also corrects Mermaid localization and reduces rendering failures in generated and cached wiki pages.

## Goals

- Mount a native MCP server at `/mcp` in the existing FastAPI process.
- Preserve the behavior of the existing external MCP bridge.
- Add authenticated MCP write operations for ingestion, indexing, wiki generation, refresh, and deletion.
- Support standalone documentation collections and documentation attached to repositories.
- Ingest documentation websites safely, beginning with sites such as `https://agentgateway.dev/docs/`.
- Preserve original source URLs in retrieval results and generated citations.
- Keep existing repository caches and repository-only workflows working.
- Localize Mermaid UI states and recover common legacy Mermaid syntax mistakes.

## Non-goals

- A general-purpose internet crawler or search engine.
- Browser automation for JavaScript-only sites in the first release.
- Bypassing authentication, paywalls, robots policy, or access controls.
- Arbitrary local filesystem access through MCP.
- Automatic deployment or AgentGateway configuration changes as part of the repository change.

## Architecture

### Shared application services

MCP tools and REST routes will call shared Python services rather than calling each other over HTTP. Services will expose collection management, source ingestion, indexing, cached-wiki access, generation tasks, and repository question answering. This prevents REST and MCP behavior from drifting.

The MCP server will use the Python MCP SDK and Streamable HTTP transport. It will be mounted into the FastAPI ASGI application at `/mcp`, share the application lifespan, and default to stateless HTTP operation so it remains compatible with the current AgentGateway route.

### Knowledge collections

A collection is the unit that users index, query, refresh, and generate a wiki from.

Each collection has:

- a stable generated identifier;
- a user-visible name and optional description;
- zero or one repository source;
- zero or more documentation sources;
- language and model defaults;
- lifecycle state and timestamps;
- an index revision derived from normalized source content hashes.

A repository-only collection provides compatibility with today's processed repositories. A documentation-only collection is valid. Attached documentation participates in the same retrieval index as its repository.

Collection metadata will be stored in a versioned manifest under DeepWiki's existing persistent data directory. Writes will be atomic. Existing wiki cache files remain readable and are projected as legacy repository-only collections until explicitly migrated.

### Documentation sources

The first source type is an HTTPS documentation website. Discovery proceeds in this order:

1. Use an explicitly supplied `llms.txt` URL, or probe same-origin `/llms.txt`.
2. Follow documentation links from `llms.txt`, preferring linked Markdown representations.
3. Use a declared or discovered sitemap when no useful `llms.txt` index exists.
4. Fall back to a bounded same-origin HTML crawl from the supplied start URL.

HTML is reduced to semantic article content. Markdown is retained after safe normalization. Each stored document records its canonical URL, title, media type, retrieval timestamp, ETag or Last-Modified value when available, content hash, and normalized text.

Refreshes use conditional HTTP requests where supported and replace an index only after the complete new snapshot succeeds. Unchanged content does not trigger re-embedding.

### Ingestion safety

All server-side fetches will enforce:

- HTTPS by default, with an explicit development-only option for HTTP;
- DNS resolution and post-connect checks that reject loopback, link-local, private, multicast, and otherwise non-public destinations;
- validation of every redirect target;
- same-origin crawling unless an administrator allowlists another origin;
- configurable limits for pages, depth, response bytes, total bytes, and duration;
- allowlisted content types and text decoding limits;
- URL canonicalization, fragment removal, and crawl-loop prevention;
- no forwarding of MCP credentials, repository tokens, cookies, or ambient proxy credentials;
- sanitized errors that omit upstream response bodies and secrets;
- a descriptive user agent and robots-policy compliance.

The default crawl limits will be conservative and configurable only by administrators.

## MCP interface

### Authentication and authorization

The native endpoint requires an API key even when it is behind AgentGateway. Keys are stored as hashes and assigned one or both scopes:

- `deepwiki:read`
- `deepwiki:write`

Write scope includes read access. Authentication failures return generic errors. Logs record a non-secret key identifier, tool name, result, and duration, but never arguments containing credentials or complete retrieved content.

The server can be disabled through configuration. No default credential is generated into source control or container images.

### Read tools

- `list_processed_repositories`: compatibility projection matching the external bridge.
- `get_generated_wiki`: compatibility behavior for an existing repository/language wiki.
- `ask_deepwiki`: compatibility behavior for indexed repositories.
- `list_collections`: list collection summaries and status.
- `get_collection`: return safe collection and source metadata.
- `search_collection`: retrieve cited passages without generating an answer.
- `ask_collection`: answer a question using repository and documentation sources together.
- `get_task_status`: inspect ingestion, indexing, and generation tasks.

### Write tools

- `create_collection`: create an empty, repository-only, documentation-only, or combined collection.
- `update_collection`: update safe collection metadata and defaults.
- `add_repository_source`: attach the collection's single repository source.
- `add_documentation_source`: add a documentation start URL and crawl settings.
- `remove_source`: remove a source after explicit tool invocation.
- `ingest_collection`: fetch and normalize source snapshots.
- `index_collection`: build a retrieval index from the last successful snapshot.
- `refresh_collection`: ingest changed sources and rebuild the index when needed.
- `generate_collection_wiki`: start wiki generation from the indexed collection.
- `delete_collection`: delete the collection manifest, snapshots, indexes, and generated cache.

Mutating tools will have accurate MCP destructive and idempotency annotations. Long-running tools return task identifiers rather than holding MCP requests open. Duplicate submissions for the same collection and operation join the active task.

## REST and UI

REST endpoints will expose the same service operations for the web UI. A collection management area will allow users to:

- create repository, documentation, or combined collections;
- add and remove sources;
- preview discovery results before ingestion;
- configure bounded crawl options;
- start ingestion, indexing, refresh, and generation;
- inspect task progress and source-level failures;
- view last refresh and content-change status.

An administrator configuration area will show whether MCP is enabled, its endpoint, key identifiers and scopes, allowed tools, crawl limits, model defaults, and audit status. Secret values are write-only and never returned after creation.

## Mermaid improvements

The Mermaid component will source modal, loading, and error text from `LanguageContext`. Corresponding keys will be added to every supported locale, with English fallback behavior.

Generation prompts will clearly separate flowchart and sequence-diagram grammars. Flowchart instructions will require quoted labels containing punctuation and prohibit sequence arrows or colon labels. Sequence instructions will retain their current participant and message rules.

A deterministic client-side normalizer will address only well-understood legacy mistakes before rendering:

- quote unquoted node labels containing parentheses;
- convert sequence-style labeled edges used inside flowcharts to equivalent flowchart edges;
- normalize bare flowchart `->` edges to `-->`.

Normalization will be diagram-type aware and idempotent. It will not attempt speculative repair after Mermaid still rejects a chart. The localized error state will display the original chart source for diagnosis.

## Error handling and lifecycle

Ingestion, indexing, and generation are separate task phases. A failure preserves the last successful snapshot, index, and wiki. Task results identify the failed source and phase without exposing upstream bodies or secrets.

Deleting a collection is explicit and scoped as destructive. Refresh never deletes the last successful state. Removing a source creates a new collection revision and requires reindexing before answers use the updated source set.

## Compatibility and migration

- Existing `/api/processed_projects`, wiki cache, repository indexing, and wiki-generation behavior remain available.
- Compatibility MCP tools keep their existing names and input semantics.
- Legacy repository caches appear in collection listings through a read-only compatibility projection.
- The current external bridge can continue to run during migration.
- AgentGateway can later point `/deepwiki-open/mcp` directly at the DeepWiki service after native endpoint verification.
- Existing data is not destructively migrated automatically.

## Testing

Development will follow test-driven implementation. Coverage will include:

- collection manifest validation, atomic persistence, and legacy projection;
- `llms.txt`, sitemap, Markdown, and HTML discovery;
- URL canonicalization, redirect validation, DNS rebinding defenses, and crawl limits;
- conditional refresh and unchanged-content behavior;
- citation preservation from normalized documents through retrieval;
- MCP initialization, tool discovery, compatibility tools, scoped authorization, annotations, task behavior, and sanitized failures;
- REST/MCP service parity;
- Mermaid localization and English fallback;
- normalization of the screenshot's failing diagram and other observed malformed patterns;
- prompt regression checks for flowchart and sequence syntax rules;
- existing repository-only API and cache tests.

An integration test will run an in-process documentation site, ingest it into a standalone collection, index it, query it through MCP, attach the same source to a repository collection, and verify URL-backed citations in both cases.

## Delivery sequence

1. Establish shared collection models and persistence with legacy projections.
2. Add safe website discovery, snapshotting, and refresh.
3. Extend indexing and citation metadata to collections.
4. Refactor existing repository operations onto shared services.
5. Mount the authenticated native MCP endpoint and implement compatibility tools.
6. Add scoped write tools and asynchronous task integration.
7. Add collection and MCP administration UI.
8. Implement Mermaid localization, normalization, and prompt changes.
9. Run compatibility, security, frontend, backend, and container verification.

Deployment and AgentGateway cutover will be a separately confirmed operational step after repository verification.
