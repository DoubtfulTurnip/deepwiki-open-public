import os

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response, status

from api.schemas.collections import (
    Collection,
    CollectionCreate,
    DocumentationSource,
    DocumentationSourceCreate,
)
from api.security import require_admin
from api.services.collections.manager import CollectionManager
from api.services.collections.store import CollectionExists, CollectionNotFound
from api.services.collections.web import IngestionError

router = APIRouter(prefix="/api/collections", tags=["collections"])
manager = CollectionManager()


@router.get("", response_model=list[Collection])
async def list_collections():
    return manager.store.list()


@router.get("/docling/status")
async def get_docling_status():
    base_url = os.environ.get("DOCLING_SERVE_URL", "").strip().rstrip("/")
    if not base_url:
        return {"configured": False, "healthy": False, "version": None}
    headers = {}
    api_key = os.environ.get("DOCLING_SERVE_API_KEY", "").strip()
    if api_key:
        headers["X-Api-Key"] = api_key
    try:
        async with httpx.AsyncClient(
            timeout=3.0, trust_env=False, headers=headers
        ) as client:
            health = await client.get(f"{base_url}/health")
            health.raise_for_status()
            spec = await client.get(f"{base_url}/openapi.json")
            spec.raise_for_status()
        version = spec.json().get("info", {}).get("version")
        return {"configured": True, "healthy": True, "version": version}
    except (httpx.HTTPError, ValueError, TypeError):
        return {"configured": True, "healthy": False, "version": None}


@router.post("", response_model=Collection, status_code=status.HTTP_201_CREATED)
async def create_collection(
    request: CollectionCreate, _admin: None = Depends(require_admin)
):
    try:
        return manager.create(request)
    except CollectionExists as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/{collection_id}", response_model=Collection)
async def get_collection(collection_id: str):
    try:
        return manager.store.get(collection_id)
    except (CollectionNotFound, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/{collection_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_collection(collection_id: str, _admin: None = Depends(require_admin)):
    try:
        manager.store.delete(collection_id)
    except (CollectionNotFound, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{collection_id}/documentation",
    response_model=DocumentationSource,
    status_code=201,
)
async def add_documentation(
    collection_id: str,
    request: DocumentationSourceCreate,
    _admin: None = Depends(require_admin),
):
    try:
        return manager.add_documentation(collection_id, request)
    except (CollectionNotFound, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{collection_id}/documentation/{source_id}/ingest")
async def ingest_documentation(
    collection_id: str, source_id: str, _admin: None = Depends(require_admin)
):
    try:
        documents = await manager.ingest(collection_id, source_id)
        return {"source_id": source_id, "document_count": len(documents)}
    except (CollectionNotFound, LookupError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (IngestionError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/{collection_id}/index")
async def index_collection(collection_id: str, _admin: None = Depends(require_admin)):
    try:
        workspace = await manager.prepare_workspace(collection_id)
        return {
            "collection_id": collection_id,
            "state": "ready",
            "workspace": str(workspace),
        }
    except CollectionNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/{collection_id}/ask")
async def ask_collection(collection_id: str, payload: dict[str, str]):
    question = payload.get("question", "").strip()
    if not question:
        raise HTTPException(status_code=422, detail="question is required")
    try:
        return {"answer": await manager.ask(collection_id, question)}
    except CollectionNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/{collection_id}/generate")
async def generate_collection_wiki(
    collection_id: str,
    comprehensive: bool = True,
    _admin: None = Depends(require_admin),
):
    try:
        return await manager.generate_wiki(collection_id, comprehensive)
    except CollectionNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
