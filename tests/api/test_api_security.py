import pytest
from fastapi.testclient import TestClient

from acsrf.api.app import create_app
from acsrf.api.security import generate_api_key, create_thread_for_user, get_user_id_from_api_key

@pytest.fixture
def app():
    return create_app()

@pytest.fixture
def client(app):
    return TestClient(app)

@pytest.fixture
def mock_findings_state(monkeypatch):
    import acsrf.api.routes.findings as findings_route

    class DummyCompiled:
        def update_state(self, config, values):
            pass

    def fake_get_latest_state(thread_id=None):
        return {
            "thread_id": thread_id or "thread_123",
            "findings": [{"title": "F1", "description": "D1"}]
        }, DummyCompiled()

    monkeypatch.setattr(findings_route, "_get_latest_state", fake_get_latest_state)

def test_api_key_missing(client):
    response = client.get("/api/findings")
    assert response.status_code == 401
    assert "Missing X-API-KEY" in response.text

def test_api_key_invalid(client):
    response = client.get("/api/findings", headers={"X-API-KEY": "invalid-key-here"})
    assert response.status_code == 403
    assert "Invalid API key" in response.text

def test_bola_get_findings_unauthorized(client, mock_findings_state):
    api_key = generate_api_key("hacker")
    response = client.get("/api/findings?thread_id=thread_123", headers={"X-API-KEY": api_key})
    assert response.status_code == 403
    assert "Access denied" in response.text

def test_bola_get_findings_authorized(client, mock_findings_state):
    api_key = generate_api_key("legit_user")
    user_id = get_user_id_from_api_key(api_key)
    create_thread_for_user(user_id, "thread_123")
    
    response = client.get("/api/findings?thread_id=thread_123", headers={"X-API-KEY": api_key})
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["title"] == "F1"

def test_bola_approve_finding_unauthorized(client, mock_findings_state):
    api_key = generate_api_key("hacker_approver")
    response = client.post("/api/findings/0/approve?thread_id=thread_123", headers={"X-API-KEY": api_key})
    assert response.status_code == 403
    assert "Access denied" in response.text

def test_bola_approve_finding_authorized(client, mock_findings_state):
    api_key = generate_api_key("legit_approver")
    user_id = get_user_id_from_api_key(api_key)
    create_thread_for_user(user_id, "thread_123")
    
    response = client.post("/api/findings/0/approve?thread_id=thread_123", headers={"X-API-KEY": api_key})
    assert response.status_code == 200
    assert response.json()["status"] == "approved"
