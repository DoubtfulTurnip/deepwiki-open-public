import json
import os
import re
import shutil
import tempfile
from pathlib import Path

from api.schemas.collections import Collection
from api.utils import deepwiki_root

_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


class CollectionNotFound(LookupError):
    pass


class CollectionExists(ValueError):
    pass


class CollectionStore:
    def __init__(self, root: str | Path | None = None):
        self.root = Path(root or Path(deepwiki_root()) / "collections").resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _directory(self, collection_id: str) -> Path:
        if not _SAFE_ID.fullmatch(collection_id):
            raise ValueError("invalid collection identifier")
        directory = (self.root / collection_id).resolve()
        if directory.parent != self.root:
            raise ValueError("collection path escapes storage root")
        return directory

    def workspace(self, collection_id: str) -> Path:
        return self._directory(collection_id) / "workspace"

    def snapshots(self, collection_id: str) -> Path:
        return self._directory(collection_id) / "snapshots"

    def create(self, collection: Collection) -> Collection:
        directory = self._directory(collection.id)
        if directory.exists():
            raise CollectionExists(f"collection {collection.id} already exists")
        directory.mkdir(parents=True)
        return self.save(collection)

    def save(self, collection: Collection) -> Collection:
        directory = self._directory(collection.id)
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / "collection.json"
        payload = collection.model_dump_json(indent=2, exclude_computed_fields=True)
        fd, temporary = tempfile.mkstemp(
            prefix="collection.", suffix=".tmp", dir=directory
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, target)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        return collection

    def get(self, collection_id: str) -> Collection:
        path = self._directory(collection_id) / "collection.json"
        if not path.is_file():
            raise CollectionNotFound(f"collection {collection_id} was not found")
        return Collection.model_validate_json(path.read_text(encoding="utf-8"))

    def list(self) -> list[Collection]:
        collections = []
        for path in sorted(self.root.glob("*/collection.json")):
            try:
                collections.append(
                    Collection.model_validate_json(path.read_text(encoding="utf-8"))
                )
            except (OSError, ValueError, json.JSONDecodeError):
                continue
        return sorted(collections, key=lambda item: item.created_at)

    def delete(self, collection_id: str) -> None:
        directory = self._directory(collection_id)
        if not (directory / "collection.json").is_file():
            raise CollectionNotFound(f"collection {collection_id} was not found")
        shutil.rmtree(directory)
