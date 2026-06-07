from fastapi.testclient import TestClient

from backend.app.main import app

client = TestClient(app)


def test_health():
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"


def test_scenarios():
    response = client.get("/api/scenarios")
    assert response.status_code == 200
    scenarios = response.json()
    assert len(scenarios) >= 4
    assert scenarios[0]["id"]
    custom = next((s for s in scenarios if s["id"] == "custom"), None)
    assert custom is not None
    assert custom["is_custom"] is True
    assert custom["context_upload"] is not None
    assert custom["context_upload"]["enabled"] is True
    assert custom["context_upload"]["context_type"] == "reference"
    assert custom["context_upload"]["label"] == "Reference material"
