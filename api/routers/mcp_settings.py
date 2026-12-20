from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from api.security import require_admin
from api.services.mcp_settings import MCPKeyResult, MCPPublicSettings, MCPSettingsStore

router = APIRouter(prefix="/api/mcp/settings", tags=["mcp"])
store = MCPSettingsStore()


class MCPSettingsUpdate(BaseModel):
    enabled: bool
    anonymous_read: bool
    max_request_body_bytes: int
    allowed_hosts: list[str]
    allowed_origins: list[str]


class MCPKeyCreate(BaseModel):
    role: Literal["read", "write"]


@router.get("", response_model=MCPPublicSettings)
async def get_mcp_settings():
    return store.public()


@router.put("", response_model=MCPPublicSettings)
async def update_mcp_settings(
    update: MCPSettingsUpdate, _admin: None = Depends(require_admin)
):
    settings = store.load()
    settings.enabled = update.enabled
    settings.anonymous_read = update.anonymous_read
    settings.max_request_body_bytes = update.max_request_body_bytes
    settings.allowed_hosts = update.allowed_hosts
    settings.allowed_origins = update.allowed_origins
    store.save(settings)
    return store.public()


@router.post("/keys", response_model=MCPKeyResult, status_code=201)
async def create_mcp_key(request: MCPKeyCreate, _admin: None = Depends(require_admin)):
    return store.create_key(request.role)


@router.delete("/keys/{role}", response_model=MCPPublicSettings)
async def revoke_mcp_keys(
    role: Literal["read", "write"], _admin: None = Depends(require_admin)
):
    settings = store.load()
    if role == "read":
        settings.read_key_hashes = []
    else:
        settings.write_key_hashes = []
    store.save(settings)
    return store.public()
