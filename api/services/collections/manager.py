from __future__ import annotations

import asyncio
import hashlib
import os
import shutil
import threading
import tempfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from api.repository import Repo
from api.schemas import ChatCompletionRequest, ChatMessage
from api.schemas.collections import (
    Collection,
    CollectionCreate,
    DocumentationSource,
    DocumentationSourceCreate,
)
from api.schemas.repo import WikiTaskRequest, WikiTaskSubmitResult
from api.services.collections.store import CollectionStore
from api.services.collections.web import NormalizedDocument, ingest_documentation_source
from api.services.research import prepare_repo_index, research_chat
from api.services.wiki.tasks import WikiTask, generate_repo_wiki, registry


_STORE_LOCKS: defaultdict[str, threading.RLock] = defaultdict(threading.RLock)
_INGEST_LOCKS: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
_INDEX_LOCKS: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


def _now() -> datetime:
    return datetime.now(timezone.utc)


class CollectionManager:
    def __init__(self, store: CollectionStore | None = None):
        self.store = store or CollectionStore()

    def create(self, request: CollectionCreate) -> Collection:
        with _STORE_LOCKS[str(self.store.root)]:
            if request.repository:
                requested_url = request.repository.url.rstrip("/").removesuffix(".git")
                for existing in self.store.list():
                    repository = existing.repository
                    if (
                        repository
                        and repository.repo_type == request.repository.repo_type
                        and repository.url.rstrip("/").removesuffix(".git")
                        == requested_url
                    ):
                        updates = {
                            "name": request.name.strip(),
                            "updated_at": _now(),
                        }
                        for field in ("description", "language", "provider", "model"):
                            if field in request.model_fields_set:
                                updates[field] = getattr(request, field)
                        updated = existing.model_copy(
                            update=updates
                        )
                        return self.store.save(updated)
            collection = Collection(
                id=request.id or uuid4().hex,
                name=request.name.strip(),
                description=request.description,
                language=request.language,
                provider=request.provider,
                model=request.model,
                sources=[request.repository] if request.repository else [],
            )
            return self.store.create(collection)

    def add_documentation(
        self, collection_id: str, request: DocumentationSourceCreate
    ) -> DocumentationSource:
        with _STORE_LOCKS[str(self.store.root)]:
            collection = self.store.get(collection_id)
            requested_url = request.url.rstrip("/")
            existing = next(
                (
                    source
                    for source in collection.documentation
                    if source.url.rstrip("/") == requested_url
                ),
                None,
            )
            if existing:
                updated = existing.model_copy(
                    update={
                        "url": request.url,
                        "max_pages": request.max_pages,
                        "max_depth": request.max_depth,
                        "use_docling": request.use_docling,
                    }
                )
                collection.sources = [
                    updated if item.id == existing.id else item
                    for item in collection.sources
                ]
                collection.updated_at = _now()
                collection.index_state = "stale"
                self.store.save(collection)
                return updated
            source = DocumentationSource(**request.model_dump())
            collection.sources.append(source)
            collection.updated_at = _now()
            collection.index_state = "stale"
            self.store.save(collection)
            return source

    async def ingest(
        self, collection_id: str, source_id: str
    ) -> list[NormalizedDocument]:
        operation_key = f"{self.store.root}:{collection_id}:{source_id}"
        async with _INGEST_LOCKS[operation_key]:
            while True:
                with _STORE_LOCKS[str(self.store.root)]:
                    collection = self.store.get(collection_id)
                    source = next(
                        (
                            item
                            for item in collection.documentation
                            if item.id == source_id
                        ),
                        None,
                    )
                if source is None:
                    raise LookupError(
                        f"documentation source {source_id} was not found"
                    )
                snapshots = self.store.snapshots(collection_id)
                snapshots.mkdir(parents=True, exist_ok=True)
                staging = Path(
                    tempfile.mkdtemp(
                        prefix=f".ingest-{source.id}.", dir=snapshots.parent
                    )
                )
                try:
                    documents = await ingest_documentation_source(source, staging)
                except Exception as exc:
                    shutil.rmtree(staging, ignore_errors=True)
                    with _STORE_LOCKS[str(self.store.root)]:
                        collection = self.store.get(collection_id)
                        current_source = next(
                            item
                            for item in collection.documentation
                            if item.id == source_id
                        )
                        if self._ingestion_options(current_source) != self._ingestion_options(
                            source
                        ):
                            continue
                        failed_source = current_source.model_copy(
                            update={"last_error": str(exc)}
                        )
                        collection.sources = [
                            failed_source if item.id == source_id else item
                            for item in collection.sources
                        ]
                        collection.updated_at = _now()
                        self.store.save(collection)
                    raise

                aggregate_input = "".join(
                    document.content_hash for document in documents
                )
                aggregate_hash = (
                    hashlib.sha256(aggregate_input.encode("ascii")).hexdigest()
                    if aggregate_input
                    else None
                )
                with _STORE_LOCKS[str(self.store.root)]:
                    collection = self.store.get(collection_id)
                    current_source = next(
                        item
                        for item in collection.documentation
                        if item.id == source_id
                    )
                    if self._ingestion_options(current_source) != self._ingestion_options(
                        source
                    ):
                        shutil.rmtree(staging, ignore_errors=True)
                        continue
                    destination = snapshots / source.id
                    if destination.exists():
                        shutil.rmtree(destination)
                    os.replace(staging, destination)
                    updated_source = current_source.model_copy(
                        update={
                            "last_ingested_at": _now(),
                            "document_count": len(documents),
                            "content_hash": aggregate_hash,
                            "last_error": None,
                        }
                    )
                    collection.sources = [
                        updated_source if item.id == source_id else item
                        for item in collection.sources
                    ]
                    collection.updated_at = _now()
                    collection.index_state = "stale"
                    self.store.save(collection)
                return documents

    @staticmethod
    def _ingestion_options(source: DocumentationSource) -> tuple[str, int, int, bool]:
        return (source.url, source.max_pages, source.max_depth, source.use_docling)

    async def prepare_workspace(self, collection_id: str) -> Path:
        operation_key = f"{self.store.root}:{collection_id}"
        async with _INDEX_LOCKS[operation_key]:
            return await self._prepare_workspace(collection_id)

    async def _prepare_workspace(self, collection_id: str) -> Path:
        with _STORE_LOCKS[str(self.store.root)]:
            collection = self.store.get(collection_id)
            collection.index_state = "indexing"
            collection.updated_at = _now()
            self.store.save(collection)
            preparation_started_at = collection.updated_at
        workspace = self.store.workspace(collection_id)
        try:
            await asyncio.to_thread(self._rebuild_workspace, collection, workspace)
            request = self._repo_request(collection, workspace)
            await prepare_repo_index(request)
        except Exception:
            with _STORE_LOCKS[str(self.store.root)]:
                current = self.store.get(collection_id)
                current.index_state = "failed"
                current.updated_at = _now()
                self.store.save(current)
            raise
        with _STORE_LOCKS[str(self.store.root)]:
            current = self.store.get(collection_id)
            changed_during_indexing = current.updated_at != preparation_started_at
            current.index_state = "stale" if changed_during_indexing else "ready"
            if not changed_during_indexing:
                current.indexed_at = _now()
            current.updated_at = _now()
            self.store.save(current)
        return workspace

    def _rebuild_workspace(self, collection: Collection, workspace: Path) -> None:
        if workspace.exists():
            shutil.rmtree(workspace)
        workspace.mkdir(parents=True)
        repository = collection.repository
        if repository:
            repo = Repo(repository.url, repository.repo_type)
            repo.download()
            shutil.copytree(
                repo.save_path,
                workspace / "repository",
                dirs_exist_ok=True,
                ignore=shutil.ignore_patterns(".git"),
            )
        snapshots = self.store.snapshots(collection.id)
        with _STORE_LOCKS[str(self.store.root)]:
            if snapshots.exists():
                shutil.copytree(
                    snapshots, workspace / "documentation", dirs_exist_ok=True
                )
        if not any(workspace.rglob("*")):
            raise ValueError(
                "collection has no ingested repository or documentation content"
            )

    @staticmethod
    def _repo_request(collection: Collection, workspace: Path) -> ChatCompletionRequest:
        return ChatCompletionRequest(
            repo_url=str(workspace),
            type="local",
            provider=collection.provider,
            model=collection.model,
            language=collection.language,
            messages=[
                ChatMessage(
                    role="user", content="Prepare this collection for retrieval."
                )
            ],
        )

    async def ask(self, collection_id: str, question: str) -> str:
        collection = self.store.get(collection_id)
        workspace = self.store.workspace(collection_id)
        if collection.index_state != "ready" or not workspace.exists():
            raise ValueError("collection index is not ready; call index_collection first")
        request = ChatCompletionRequest(
            repo_url=str(workspace),
            type="local",
            provider=collection.provider,
            model=collection.model,
            language=collection.language,
            messages=[ChatMessage(role="user", content=question)],
        )
        response = ""
        async for chunk in await research_chat(request):
            response += chunk
        return response

    async def generate_wiki(
        self, collection_id: str, comprehensive: bool = True
    ) -> WikiTaskSubmitResult:
        collection = self.store.get(collection_id)
        workspace = self.store.workspace(collection_id)
        if collection.index_state != "ready" or not workspace.exists():
            await self.prepare_workspace(collection_id)
            collection = self.store.get(collection_id)
        request = WikiTaskRequest(
            owner="collections",
            repo=collection.id,
            repo_url=str(workspace),
            type="local",
            provider=collection.provider,
            model=collection.model,
            language=collection.language,
            comprehensive=comprehensive,
        )
        return await registry.submit(
            WikiTask.from_wiki_request(request), generate_repo_wiki
        )
