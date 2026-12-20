import asyncio
import shutil
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from pydantic import ValidationError

from api.schemas.collections import (
    Collection,
    CollectionCreate,
    DocumentationSource,
    DocumentationSourceCreate,
    RepositorySource,
)
from api.services.collections.manager import CollectionManager
from api.services.collections.store import CollectionNotFound, CollectionStore


def test_collection_supports_standalone_and_attached_documentation():
    standalone = Collection(name="Agentgateway docs")
    standalone.sources.append(DocumentationSource(url="https://agentgateway.dev/docs/"))
    assert standalone.repository is None
    assert standalone.documentation[0].url == "https://agentgateway.dev/docs/"

    attached = Collection(
        name="Agentgateway",
        sources=[
            RepositorySource(
                url="https://github.com/agentgateway/agentgateway", repo_type="github"
            ),
            DocumentationSource(url="https://agentgateway.dev/docs/"),
        ],
    )
    assert attached.repository is not None
    assert len(attached.documentation) == 1


def test_collection_rejects_duplicate_repository_sources():
    with pytest.raises(ValidationError, match="one repository"):
        Collection(
            name="bad",
            sources=[
                RepositorySource(url="https://github.com/a/a", repo_type="github"),
                RepositorySource(url="https://github.com/b/b", repo_type="github"),
            ],
        )


def test_store_round_trip_list_and_delete(tmp_path: Path):
    store = CollectionStore(tmp_path)
    collection = Collection(
        name="Docs", sources=[DocumentationSource(url="https://example.com/docs/")]
    )

    store.create(collection)
    assert store.get(collection.id) == collection
    assert store.list() == [collection]
    assert (tmp_path / collection.id / "collection.json").exists()

    store.delete(collection.id)
    with pytest.raises(CollectionNotFound):
        store.get(collection.id)


def test_create_reuses_collection_for_the_same_repository(tmp_path: Path):
    manager = CollectionManager(CollectionStore(tmp_path))
    request = CollectionCreate(
        name="Agentgateway",
        repository=RepositorySource(
            url="https://github.com/agentgateway/agentgateway",
            repo_type="github",
        ),
    )

    first = manager.create(request)
    second = manager.create(request)

    assert second.id == first.id
    assert [item.id for item in manager.store.list()] == [first.id]


def test_add_documentation_reuses_existing_source(tmp_path: Path):
    manager = CollectionManager(CollectionStore(tmp_path))
    collection = manager.create(CollectionCreate(name="Agentgateway"))
    request = DocumentationSourceCreate(url="https://agentgateway.dev/docs/")

    first = manager.add_documentation(collection.id, request)
    second = manager.add_documentation(collection.id, request)

    assert second.id == first.id
    assert len(manager.store.get(collection.id).documentation) == 1


def test_reattaching_documentation_updates_ingestion_options(tmp_path: Path):
    manager = CollectionManager(CollectionStore(tmp_path))
    collection = manager.create(CollectionCreate(name="Agentgateway"))
    first = manager.add_documentation(
        collection.id,
        DocumentationSourceCreate(
            url="https://agentgateway.dev/docs/", max_pages=10, use_docling=False
        ),
    )

    updated = manager.add_documentation(
        collection.id,
        DocumentationSourceCreate(
            url="https://agentgateway.dev/docs", max_pages=300, use_docling=True
        ),
    )

    assert updated.id == first.id
    assert updated.max_pages == 300
    assert updated.use_docling is True
    assert manager.store.get(collection.id).documentation == [updated]


def test_reusing_repository_updates_generation_settings(tmp_path: Path):
    manager = CollectionManager(CollectionStore(tmp_path))
    repository = RepositorySource(url="https://github.com/acme/widgets", repo_type="github")
    first = manager.create(
        CollectionCreate(
            name="Old name",
            language="en",
            provider="google",
            model="old-model",
            repository=repository,
        )
    )
    updated = manager.create(
        CollectionCreate(
            name="New name",
            language="ja",
            provider="openai",
            model="new-model",
            repository=repository,
        )
    )

    assert updated.id == first.id
    assert (updated.name, updated.language, updated.provider, updated.model) == (
        "New name",
        "ja",
        "openai",
        "new-model",
    )


def test_reusing_repository_preserves_omitted_model_settings(tmp_path: Path):
    manager = CollectionManager(CollectionStore(tmp_path))
    repository = RepositorySource(url="https://github.com/acme/widgets", repo_type="github")
    manager.create(
        CollectionCreate(
            name="Configured",
            provider="openai",
            model="gpt-custom",
            repository=repository,
        )
    )

    updated = manager.create(CollectionCreate(name="Configured", repository=repository))

    assert (updated.provider, updated.model) == ("openai", "gpt-custom")


def test_concurrent_documentation_attachments_are_not_lost(tmp_path: Path):
    manager = CollectionManager(CollectionStore(tmp_path))
    collection = manager.create(CollectionCreate(name="Concurrent docs"))
    requests = [
        DocumentationSourceCreate(url=f"https://example.com/docs/{position}")
        for position in range(8)
    ]

    with ThreadPoolExecutor(max_workers=8) as pool:
        attached = list(
            pool.map(lambda request: manager.add_documentation(collection.id, request), requests)
        )

    stored = manager.store.get(collection.id)
    assert {source.id for source in stored.documentation} == {
        source.id for source in attached
    }


@pytest.mark.asyncio
async def test_attachment_during_ingestion_is_not_lost(tmp_path: Path, monkeypatch):
    manager = CollectionManager(CollectionStore(tmp_path))
    collection = manager.create(CollectionCreate(name="Concurrent ingestion"))
    first = manager.add_documentation(
        collection.id, DocumentationSourceCreate(url="https://example.com/docs/one")
    )
    started = asyncio.Event()
    release = asyncio.Event()

    async def delayed_ingestion(*_args, **_kwargs):
        started.set()
        await release.wait()
        return []

    monkeypatch.setattr(
        "api.services.collections.manager.ingest_documentation_source",
        delayed_ingestion,
    )
    ingestion = asyncio.create_task(manager.ingest(collection.id, first.id))
    await started.wait()
    second = manager.add_documentation(
        collection.id, DocumentationSourceCreate(url="https://example.com/docs/two")
    )
    release.set()
    await ingestion

    stored = manager.store.get(collection.id)
    assert {source.id for source in stored.documentation} == {first.id, second.id}


@pytest.mark.asyncio
async def test_reattachment_during_ingestion_retries_with_new_options(
    tmp_path: Path, monkeypatch
):
    manager = CollectionManager(CollectionStore(tmp_path))
    collection = manager.create(CollectionCreate(name="Changing ingestion"))
    source = manager.add_documentation(
        collection.id,
        DocumentationSourceCreate(url="https://example.com/docs", max_pages=10),
    )
    started = asyncio.Event()
    release = asyncio.Event()
    attempted_pages = []

    async def delayed_ingestion(current_source, destination, **_kwargs):
        attempted_pages.append(current_source.max_pages)
        destination.mkdir(parents=True, exist_ok=True)
        (destination / "result.md").write_text(str(current_source.max_pages))
        if current_source.max_pages == 10:
            started.set()
            await release.wait()
        return []

    monkeypatch.setattr(
        "api.services.collections.manager.ingest_documentation_source",
        delayed_ingestion,
    )
    ingestion = asyncio.create_task(manager.ingest(collection.id, source.id))
    await started.wait()
    manager.add_documentation(
        collection.id,
        DocumentationSourceCreate(url="https://example.com/docs", max_pages=20),
    )
    release.set()
    await ingestion

    assert attempted_pages == [10, 20]
    assert (manager.store.snapshots(collection.id) / source.id / "result.md").read_text() == "20"


@pytest.mark.asyncio
async def test_concurrent_index_requests_are_serialized(tmp_path: Path, monkeypatch):
    manager = CollectionManager(CollectionStore(tmp_path))
    collection = manager.create(CollectionCreate(name="Index once at a time"))
    active = 0
    maximum_active = 0

    monkeypatch.setattr(manager, "_rebuild_workspace", lambda *_args: None)

    async def delayed_prepare(_request):
        nonlocal active, maximum_active
        active += 1
        maximum_active = max(maximum_active, active)
        await asyncio.sleep(0.02)
        active -= 1

    monkeypatch.setattr("api.services.collections.manager.prepare_repo_index", delayed_prepare)

    await asyncio.gather(
        manager.prepare_workspace(collection.id),
        manager.prepare_workspace(collection.id),
    )

    assert maximum_active == 1


def test_snapshot_copy_blocks_collection_mutations(tmp_path: Path, monkeypatch):
    manager = CollectionManager(CollectionStore(tmp_path))
    collection = manager.create(CollectionCreate(name="Snapshot coordination"))
    source = manager.add_documentation(
        collection.id, DocumentationSourceCreate(url="https://example.com/docs/one")
    )
    source_snapshots = manager.store.snapshots(collection.id) / source.id
    source_snapshots.mkdir(parents=True)
    (source_snapshots / "page.md").write_text("content")
    copy_started = Event()
    release_copy = Event()
    mutation_started = Event()
    mutation_finished = Event()
    real_copytree = shutil.copytree

    def blocking_copytree(source_path, destination_path, *args, **kwargs):
        if Path(source_path) == manager.store.snapshots(collection.id):
            copy_started.set()
            release_copy.wait(timeout=2)
        return real_copytree(source_path, destination_path, *args, **kwargs)

    monkeypatch.setattr("api.services.collections.manager.shutil.copytree", blocking_copytree)

    def attach_second_source():
        mutation_started.set()
        try:
            return manager.add_documentation(
                collection.id,
                DocumentationSourceCreate(url="https://example.com/docs/two"),
            )
        finally:
            mutation_finished.set()

    with ThreadPoolExecutor(max_workers=2) as pool:
        rebuild = pool.submit(manager._rebuild_workspace, collection, tmp_path / "workspace")
        assert copy_started.wait(timeout=2)
        mutation = pool.submit(attach_second_source)
        assert mutation_started.wait(timeout=2)
        assert not mutation_finished.wait(timeout=0.2)
        release_copy.set()
        rebuild.result(timeout=2)
        mutation.result(timeout=2)


@pytest.mark.parametrize("collection_id", ["../escape", "x/y", "", "."])
def test_store_confines_collection_paths(tmp_path: Path, collection_id: str):
    store = CollectionStore(tmp_path)
    with pytest.raises((ValueError, CollectionNotFound)):
        store.get(collection_id)
