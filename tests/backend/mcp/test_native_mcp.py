from pathlib import Path

from fastapi.testclient import TestClient

import api.mcp_server.server as native_mcp
from api.main import app
from api.services.collections.manager import CollectionManager
from api.services.collections.store import CollectionStore
from api.services.mcp_settings import MCPSettingsStore

HEADERS = {"Accept": "application/json, text/event-stream"}


def call(
    client: TestClient, method: str, params: dict, request_id: int = 1, headers=None
):
    return client.post(
        "/mcp/",
        json={"jsonrpc": "2.0", "id": request_id, "method": method, "params": params},
        headers={**HEADERS, **(headers or {})},
    )


def test_native_mcp_protocol_auth_and_host_controls(tmp_path: Path, monkeypatch):
    settings = MCPSettingsStore(tmp_path / "mcp-settings.json")
    monkeypatch.setattr(native_mcp, "settings_store", settings)
    collection_store = CollectionStore(tmp_path / "collections")
    monkeypatch.setattr(native_mcp, "collections", CollectionManager(collection_store))

    with TestClient(app) as client:
        response = call(client, "tools/list", {})
        denied = call(
            client,
            "tools/call",
            {"name": "create_collection", "arguments": {"name": "Denied"}},
        )
        key = settings.create_key("write").key
        allowed = call(
            client,
            "tools/call",
            {"name": "create_collection", "arguments": {"name": "Allowed"}},
            request_id=2,
            headers={"Authorization": f"Bearer {key}"},
        )
        host_denied = client.post(
            "/mcp/",
            json={"jsonrpc": "2.0", "id": 3, "method": "tools/list", "params": {}},
            headers={**HEADERS, "Host": "unexpected.invalid"},
        )

    assert response.status_code == 200
    names = {tool["name"] for tool in response.json()["result"]["tools"]}
    assert {
        "list_processed_repositories",
        "get_generated_wiki",
        "ask_deepwiki",
    } <= names
    assert {
        "list_collections",
        "create_collection",
        "add_documentation_source",
        "ingest_collection_documentation",
        "index_collection",
        "ask_collection",
        "delete_collection",
    } <= names
    assert denied.json()["result"]["isError"] is True
    assert "write-scoped" in denied.json()["result"]["content"][0]["text"]
    assert allowed.json()["result"].get("isError", False) is False
    assert [item.name for item in collection_store.list()] == ["Allowed"]
    assert host_denied.status_code == 421
