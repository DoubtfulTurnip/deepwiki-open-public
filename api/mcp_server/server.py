from __future__ import annotations

from contextvars import ContextVar
from fnmatch import fnmatch
from typing import Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from starlette.responses import JSONResponse

from api.schemas.collections import (
    CollectionCreate,
    DocumentationSourceCreate,
    RepositorySource,
)
from api.services.collections.manager import CollectionManager
from api.services.mcp_settings import MCPSettingsStore
from api.services.wiki import list_processed_projects, read_wiki_cache

READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False)
DESTRUCTIVE = ToolAnnotations(
    readOnlyHint=False, destructiveHint=True, idempotentHint=True
)
REMOTE_REPO_TYPES = {"github", "gitlab", "bitbucket"}
_scope: ContextVar[Literal["none", "read", "write"]] = ContextVar(
    "mcp_scope", default="none"
)
settings_store = MCPSettingsStore()
collections = CollectionManager()

mcp = FastMCP(
    "Open DeepWiki",
    instructions=(
        "Read generated repository wikis and manage repository/documentation collections. "
        "Write operations require a write-scoped DeepWiki API key."
    ),
    stateless_http=True,
    json_response=True,
    streamable_http_path="/",
    max_request_body_size=64 * 1024 * 1024,
    # Host and Origin checks are applied by MCPAccessMiddleware from live UI settings.
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)


def _require(required: Literal["read", "write"]) -> None:
    current = _scope.get()
    if current == "none" or (required == "write" and current != "write"):
        raise PermissionError(f"a {required}-scoped DeepWiki MCP key is required")


@mcp.tool(annotations=READ)
async def list_processed_repositories() -> dict:
    """List repositories that already have a generated DeepWiki wiki."""
    _require("read")
    projects = await list_processed_projects()
    return {
        "repositories": [
            {
                "owner": item.owner,
                "repo": item.repo,
                "repo_type": item.repo_type,
                "language": item.language,
            }
            for item in projects
            if item.repo_type in REMOTE_REPO_TYPES
        ]
    }


@mcp.tool(annotations=READ)
async def get_generated_wiki(repository: str, language: str = "en") -> dict:
    """Read a generated wiki. Repository must be the unique owner/repo name."""
    _require("read")
    parts = repository.removesuffix(".git").strip("/").split("/")
    if len(parts) != 2:
        raise ValueError("repository must have the form owner/repo")
    owner, repo = parts
    matches = [
        item
        for item in await list_processed_projects()
        if item.owner.lower() == owner.lower()
        and item.repo.lower() == repo.lower()
        and item.language == language
        and item.repo_type in REMOTE_REPO_TYPES
    ]
    if len(matches) != 1:
        raise ValueError(
            "repository/language is not uniquely present; list repositories first"
        )
    item = matches[0]
    wiki = await read_wiki_cache(item.owner, item.repo, item.repo_type, item.language)
    if wiki is None:
        raise ValueError("generated wiki is unavailable")
    return {
        "repository": f"{item.owner}/{item.repo}",
        "pages": [
            {"id": page.id, "title": page.title, "content": page.content}
            for page in wiki.generated_pages.values()
        ],
    }


@mcp.tool(annotations=READ)
async def ask_deepwiki(repository: str, question: str, language: str = "en") -> dict:
    """Ask a generated/indexed repository wiki a question (compatibility tool)."""
    _require("read")
    parts = repository.removesuffix(".git").strip("/").split("/")
    if len(parts) != 2:
        raise ValueError("repository must have the form owner/repo")
    matches = [
        item
        for item in await list_processed_projects()
        if item.owner.lower() == parts[0].lower()
        and item.repo.lower() == parts[1].lower()
        and item.language == language
        and item.repo_type in REMOTE_REPO_TYPES
    ]
    if len(matches) != 1:
        raise ValueError(
            "repository/language is not uniquely present; list repositories first"
        )
    item = matches[0]
    wiki = await read_wiki_cache(item.owner, item.repo, item.repo_type, item.language)
    if wiki is None:
        raise ValueError("generated wiki is unavailable")
    fallback_hosts = {
        "github": "github.com",
        "gitlab": "gitlab.com",
        "bitbucket": "bitbucket.org",
    }
    repository_url = (
        wiki.repo.repoUrl
        if wiki.repo and wiki.repo.repoUrl
        else f"https://{fallback_hosts[item.repo_type]}/{item.owner}/{item.repo}"
    )
    collection = collections.create(
        CollectionCreate(
            name=f"{item.owner}/{item.repo}",
            language=language,
            provider=wiki.provider or "google",
            model=wiki.model,
            repository=RepositorySource(
                url=repository_url,
                repo_type=item.repo_type,
            ),
        )
    )
    try:
        await collections.prepare_workspace(collection.id)
        answer = await collections.ask(collection.id, question)
    finally:
        collections.store.delete(collection.id)
    return {"repository": repository, "answer": answer}


@mcp.tool(annotations=READ)
async def list_collections() -> dict:
    """List repository/documentation collections."""
    _require("read")
    return {
        "collections": [
            item.model_dump(mode="json") for item in collections.store.list()
        ]
    }


@mcp.tool(annotations=READ)
async def get_collection(collection_id: str) -> dict:
    """Get collection metadata and source status."""
    _require("read")
    return collections.store.get(collection_id).model_dump(mode="json")


@mcp.tool(annotations=WRITE)
async def create_collection(
    name: str,
    description: str = "",
    language: str = "en",
    provider: str = "google",
    model: str | None = None,
    repository_url: str | None = None,
    repository_type: Literal["github", "gitlab", "bitbucket", "local"] = "github",
) -> dict:
    """Create a standalone documentation collection or one attached to a repository."""
    _require("write")
    repository = (
        RepositorySource(url=repository_url, repo_type=repository_type)
        if repository_url
        else None
    )
    created = collections.create(
        CollectionCreate(
            name=name,
            description=description,
            language=language,
            provider=provider,
            model=model,
            repository=repository,
        )
    )
    return created.model_dump(mode="json")


@mcp.tool(annotations=WRITE)
async def add_documentation_source(
    collection_id: str,
    url: str,
    max_pages: int = 200,
    max_depth: int = 6,
) -> dict:
    """Attach an HTTPS documentation website to a collection."""
    _require("write")
    source = collections.add_documentation(
        collection_id,
        DocumentationSourceCreate(url=url, max_pages=max_pages, max_depth=max_depth),
    )
    return source.model_dump(mode="json")


@mcp.tool(annotations=WRITE)
async def ingest_collection_documentation(collection_id: str, source_id: str) -> dict:
    """Discover and snapshot one collection documentation source."""
    _require("write")
    documents = await collections.ingest(collection_id, source_id)
    return {
        "collection_id": collection_id,
        "source_id": source_id,
        "document_count": len(documents),
    }


@mcp.tool(annotations=WRITE)
async def index_collection(collection_id: str) -> dict:
    """Build or rebuild the retrieval index for repository and documentation content."""
    _require("write")
    workspace = await collections.prepare_workspace(collection_id)
    return {
        "collection_id": collection_id,
        "state": "ready",
        "workspace": str(workspace),
    }


@mcp.tool(annotations=READ)
async def ask_collection(collection_id: str, question: str) -> dict:
    """Ask a question across a collection's repository and attached documentation."""
    _require("read")
    return {
        "collection_id": collection_id,
        "answer": await collections.ask(collection_id, question),
    }


@mcp.tool(annotations=READ)
async def get_collection_wiki(collection_id: str) -> dict:
    """Read the generated wiki for a collection."""
    _require("read")
    collection = collections.store.get(collection_id)
    wiki = await read_wiki_cache(
        "collections", collection_id, "local", collection.language
    )
    if wiki is None:
        raise ValueError("this collection does not have a generated wiki")
    return {
        "collection_id": collection_id,
        "pages": [
            page.model_dump(mode="json") for page in wiki.generated_pages.values()
        ],
    }


@mcp.tool(annotations=WRITE)
async def generate_collection_wiki(
    collection_id: str, comprehensive: bool = True
) -> dict:
    """Start generating a DeepWiki wiki from combined collection content."""
    _require("write")
    result = await collections.generate_wiki(collection_id, comprehensive)
    return result.model_dump(mode="json")


@mcp.tool(annotations=DESTRUCTIVE)
async def delete_collection(collection_id: str) -> dict:
    """Permanently delete a collection, its snapshots, and its workspace."""
    _require("write")
    collections.store.delete(collection_id)
    return {"collection_id": collection_id, "deleted": True}


@mcp.custom_route("/health", methods=["GET"])
async def health(_request):
    settings = settings_store.load()
    return JSONResponse(
        {
            "status": "healthy" if settings.enabled else "disabled",
            "service": "deepwiki-mcp",
        }
    )


class MCPAccessMiddleware:
    def __init__(self, wrapped):
        self.wrapped = wrapped

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.wrapped(scope, receive, send)
            return
        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        settings = settings_store.load()
        body = bytearray()
        more_body = True
        while more_body:
            message = await receive()
            if message.get("type") != "http.request":
                continue
            body.extend(message.get("body", b""))
            if len(body) > settings.max_request_body_bytes:
                response = JSONResponse(
                    {"error": "MCP request exceeded the configured size limit"},
                    status_code=413,
                )
                await response(scope, receive, send)
                return
            more_body = message.get("more_body", False)
        delivered = False

        async def replay_receive():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return {"type": "http.disconnect"}

        host = headers.get(b"host", b"").decode("latin-1").lower()
        if not host or not any(
            fnmatch(host, pattern.lower()) for pattern in settings.allowed_hosts
        ):
            response = JSONResponse(
                {"error": "MCP Host header is not allowed"}, status_code=421
            )
            await response(scope, receive, send)
            return
        origin = headers.get(b"origin", b"").decode("latin-1")
        if origin and origin not in settings.allowed_origins:
            response = JSONResponse(
                {"error": "MCP Origin header is not allowed"}, status_code=403
            )
            await response(scope, receive, send)
            return
        authorization = headers.get(b"authorization", b"").decode("latin-1")
        key = None
        if authorization.lower().startswith("bearer "):
            key = authorization[7:].strip()
        if not key:
            key = headers.get(b"x-api-key", b"").decode("latin-1") or None
        granted = settings_store.authorize(key)
        if granted == "none":
            response = JSONResponse(
                {"error": "DeepWiki MCP is disabled or authentication is required"},
                status_code=401,
            )
            await response(scope, receive, send)
            return
        token = _scope.set(granted)
        try:
            await self.wrapped(scope, replay_receive, send)
        finally:
            _scope.reset(token)


class RestartableMCPApplication:
    """Recreate the SDK transport for each ASGI lifespan (including test clients)."""

    def __init__(self):
        self.current = None

    def reset(self):
        # MCP's session manager is deliberately single-use. A real server has one
        # lifespan, while test and embedded ASGI hosts may start the app repeatedly.
        mcp._session_manager = None
        self.current = MCPAccessMiddleware(mcp.streamable_http_app())
        return mcp.session_manager

    async def __call__(self, scope, receive, send):
        if self.current is None:
            response = JSONResponse(
                {"error": "MCP transport is not running"}, status_code=503
            )
            await response(scope, receive, send)
            return
        await self.current(scope, receive, send)


app = RestartableMCPApplication()


def reset_mcp_transport():
    return app.reset()
