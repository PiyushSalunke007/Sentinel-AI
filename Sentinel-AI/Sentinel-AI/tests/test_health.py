from fastapi.testclient import TestClient

from app import database


def test_health_reports_connected_database(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["service"] == "Sentinel AI"
    assert body["database"] == "connected"
    assert body["status"] == "online"


def test_health_reports_disconnected_database(client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(database, "ping_database", lambda: False)
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["database"] == "disconnected"
    assert body["status"] == "degraded"
