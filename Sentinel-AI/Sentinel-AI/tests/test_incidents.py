from fastapi.testclient import TestClient


def _create_incident(client: TestClient, incident_type: str = "FIRE") -> dict:
    response = client.post("/api/incidents", json={"incident_type": incident_type})
    assert response.status_code == 201, response.text
    return response.json()


def test_create_incident_starts_detected(client: TestClient) -> None:
    body = _create_incident(client, "SMOKE")
    assert body["status"] == "DETECTED"
    assert body["incident_type"] == "SMOKE"
    assert body["severity"] is None
    assert body["verified_at"] is None
    assert body["escalated_at"] is None
    assert body["verified_by"] is None
    assert body["incident_id"].startswith("INC-")


def test_create_incident_ignores_supplied_status(client: TestClient) -> None:
    response = client.post(
        "/api/incidents",
        json={"incident_type": "FIRE", "status": "VERIFIED"},
    )
    assert response.status_code == 201
    assert response.json()["status"] == "DETECTED"


def test_get_incident_returns_created_data(client: TestClient) -> None:
    created = _create_incident(client, "INTRUSION")
    response = client.get(f"/api/incidents/{created['incident_id']}")
    assert response.status_code == 200
    body = response.json()
    assert body["incident_id"] == created["incident_id"]
    assert body["incident_type"] == "INTRUSION"
    assert body["status"] == "DETECTED"


def test_list_incidents_empty_without_records(client: TestClient) -> None:
    response = client.get("/api/incidents")
    assert response.status_code == 200
    assert response.json() == []


def test_detected_to_verified(client: TestClient) -> None:
    created = _create_incident(client)
    response = client.post(
        f"/api/incidents/{created['incident_id']}/verify",
        json={"decision": "TRUE", "verified_by": "Observer"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "VERIFIED"
    assert body["verified_by"] == "Observer"
    assert body["verified_at"] is not None


def test_detected_to_false_positive(client: TestClient) -> None:
    created = _create_incident(client)
    response = client.post(
        f"/api/incidents/{created['incident_id']}/verify",
        json={"decision": "FALSE", "verified_by": "Observer"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "FALSE_POSITIVE"
    assert body["verified_by"] == "Observer"
    assert body["verified_at"] is not None


def _verify_true(client: TestClient, incident_id: str) -> None:
    response = client.post(
        f"/api/incidents/{incident_id}/verify",
        json={"decision": "TRUE", "verified_by": "Observer"},
    )
    assert response.status_code == 200


def test_verified_to_escalated_low(client: TestClient) -> None:
    created = _create_incident(client)
    _verify_true(client, created["incident_id"])
    response = client.post(
        f"/api/incidents/{created['incident_id']}/escalate",
        json={"severity": "LOW"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ESCALATED"
    assert body["severity"] == "LOW"
    assert body["escalated_at"] is not None


def test_verified_to_escalated_medium(client: TestClient) -> None:
    created = _create_incident(client)
    _verify_true(client, created["incident_id"])
    response = client.post(
        f"/api/incidents/{created['incident_id']}/escalate",
        json={"severity": "MEDIUM"},
    )
    assert response.status_code == 200
    assert response.json()["severity"] == "MEDIUM"
    assert response.json()["status"] == "ESCALATED"


def test_verified_to_escalated_high(client: TestClient) -> None:
    created = _create_incident(client)
    _verify_true(client, created["incident_id"])
    response = client.post(
        f"/api/incidents/{created['incident_id']}/escalate",
        json={"severity": "HIGH"},
    )
    assert response.status_code == 200
    assert response.json()["severity"] == "HIGH"
    assert response.json()["status"] == "ESCALATED"


def test_detected_cannot_escalate(client: TestClient) -> None:
    created = _create_incident(client)
    response = client.post(
        f"/api/incidents/{created['incident_id']}/escalate",
        json={"severity": "HIGH"},
    )
    assert response.status_code == 409
    assert client.get(f"/api/incidents/{created['incident_id']}").json()["status"] == "DETECTED"


def test_false_positive_cannot_verify(client: TestClient) -> None:
    created = _create_incident(client)
    client.post(
        f"/api/incidents/{created['incident_id']}/verify",
        json={"decision": "FALSE", "verified_by": "Observer"},
    )
    response = client.post(
        f"/api/incidents/{created['incident_id']}/verify",
        json={"decision": "TRUE", "verified_by": "Observer"},
    )
    assert response.status_code == 409


def test_false_positive_cannot_escalate(client: TestClient) -> None:
    created = _create_incident(client)
    client.post(
        f"/api/incidents/{created['incident_id']}/verify",
        json={"decision": "FALSE", "verified_by": "Observer"},
    )
    response = client.post(
        f"/api/incidents/{created['incident_id']}/escalate",
        json={"severity": "HIGH"},
    )
    assert response.status_code == 409


def test_escalated_cannot_verify(client: TestClient) -> None:
    created = _create_incident(client)
    _verify_true(client, created["incident_id"])
    client.post(
        f"/api/incidents/{created['incident_id']}/escalate",
        json={"severity": "HIGH"},
    )
    response = client.post(
        f"/api/incidents/{created['incident_id']}/verify",
        json={"decision": "TRUE", "verified_by": "Observer"},
    )
    assert response.status_code == 409


def test_escalation_without_severity_fails(client: TestClient) -> None:
    created = _create_incident(client)
    _verify_true(client, created["incident_id"])
    response = client.post(f"/api/incidents/{created['incident_id']}/escalate", json={})
    assert response.status_code == 422


def test_invalid_incident_type_fails(client: TestClient) -> None:
    response = client.post("/api/incidents", json={"incident_type": "ALIEN_INVASION"})
    assert response.status_code == 422


def test_nonexistent_incident_returns_404(client: TestClient) -> None:
    response = client.get("/api/incidents/INC-19990101-999999")
    assert response.status_code == 404
