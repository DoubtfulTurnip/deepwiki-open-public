from fastapi.testclient import TestClient

from api.main import app


def test_docling_status_reports_unconfigured(monkeypatch):
    monkeypatch.delenv("DOCLING_SERVE_URL", raising=False)

    with TestClient(app) as client:
        response = client.get("/api/collections/docling/status")

    assert response.status_code == 200
    assert response.json() == {
        "configured": False,
        "healthy": False,
        "version": None,
    }
