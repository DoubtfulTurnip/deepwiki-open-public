from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import tempfile
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from api.utils import deepwiki_root


class MCPSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    anonymous_read: bool = True
    max_request_body_bytes: int = Field(
        default=4 * 1024 * 1024, ge=65536, le=64 * 1024 * 1024
    )
    allowed_hosts: list[str] = Field(
        default_factory=lambda: [
            "localhost:*",
            "127.0.0.1:*",
            "deepwiki:*",
            "deepwiki-api:*",
            "testserver",
        ]
    )
    allowed_origins: list[str] = Field(default_factory=list)
    read_key_hashes: list[str] = Field(default_factory=list)
    write_key_hashes: list[str] = Field(default_factory=list)


class MCPPublicSettings(BaseModel):
    enabled: bool
    anonymous_read: bool
    max_request_body_bytes: int
    allowed_hosts: list[str]
    allowed_origins: list[str]
    read_key_count: int
    write_key_count: int
    endpoint: str = "/mcp/"


class MCPKeyResult(BaseModel):
    key: str
    role: Literal["read", "write"]


def _hash_key(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


class MCPSettingsStore:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path or Path(deepwiki_root()) / "mcp-settings.json")

    def load(self) -> MCPSettings:
        if not self.path.exists():
            settings = MCPSettings()
            env_read = os.environ.get("DEEPWIKI_MCP_READ_KEYS", "")
            env_write = os.environ.get("DEEPWIKI_MCP_WRITE_KEYS", "")
            settings.read_key_hashes = [
                _hash_key(key.strip()) for key in env_read.split(",") if key.strip()
            ]
            settings.write_key_hashes = [
                _hash_key(key.strip()) for key in env_write.split(",") if key.strip()
            ]
            return settings
        return MCPSettings.model_validate_json(self.path.read_text(encoding="utf-8"))

    def save(self, settings: MCPSettings) -> MCPSettings:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(
            prefix="mcp-settings.", suffix=".tmp", dir=self.path.parent
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(settings.model_dump_json(indent=2))
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        return settings

    def public(self) -> MCPPublicSettings:
        settings = self.load()
        return MCPPublicSettings(
            enabled=settings.enabled,
            anonymous_read=settings.anonymous_read,
            max_request_body_bytes=settings.max_request_body_bytes,
            allowed_hosts=settings.allowed_hosts,
            allowed_origins=settings.allowed_origins,
            read_key_count=len(settings.read_key_hashes),
            write_key_count=len(settings.write_key_hashes),
        )

    def create_key(self, role: Literal["read", "write"]) -> MCPKeyResult:
        key = "dwk_" + secrets.token_urlsafe(32)
        settings = self.load()
        target = (
            settings.read_key_hashes if role == "read" else settings.write_key_hashes
        )
        target.append(_hash_key(key))
        self.save(settings)
        return MCPKeyResult(key=key, role=role)

    def authorize(self, key: str | None) -> Literal["none", "read", "write"]:
        settings = self.load()
        if not settings.enabled:
            return "none"
        if key:
            digest = _hash_key(key)
            if any(
                hmac.compare_digest(digest, item) for item in settings.write_key_hashes
            ):
                return "write"
            if any(
                hmac.compare_digest(digest, item) for item in settings.read_key_hashes
            ):
                return "read"
        return "read" if settings.anonymous_read else "none"
