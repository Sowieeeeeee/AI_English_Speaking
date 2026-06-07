import io

from fastapi.testclient import TestClient

from backend.app.core.session_store import session_store, SESSIONS_DIR
from backend.app.main import app
from backend.app.services import scoring
from tests.helpers import post_start_session

client = TestClient(app)

FAKE_AUDIO = b"0" * 500


def _start_and_talk(scenario_id: str = "interview") -> str:
    """Create a session, send one dialogue turn, and return session_id."""
    res = post_start_session(client, scenario_id)
    assert res.status_code == 200
    sid = res.json()["session_id"]

    res = client.post(
        "/api/dialogue",
        data={"session_id": sid},
        files={"audio": ("test.webm", io.BytesIO(FAKE_AUDIO), "audio/webm")},
    )
    assert res.status_code == 200
    return sid


def test_mock_scoring_generates_scores():
    """Mock scoring produces valid score objects for each user turn."""
    transcript = [
        {"role": "assistant", "text": "Tell me about yourself.", "at": "", "kind": "opening"},
        {"role": "user", "text": "I am a software engineer from Paris.", "at": ""},
        {"role": "assistant", "text": "What motivates you?", "at": ""},
        {"role": "user", "text": "I love solving hard problems.", "at": ""},
    ]
    import asyncio
    result = asyncio.run(scoring.score_session(transcript, "interview"))
    assert result["mock"] is True
    assert len(result["turns"]) == 2
    for t in result["turns"]:
        assert 1 <= t["grammar"] <= 10
        assert 1 <= t["fluency"] <= 10
        assert 1 <= t["relevance"] <= 10
        assert 1 <= t["vocabulary"] <= 10
        assert 1 <= t["overall"] <= 10
        assert isinstance(t["feedback"], str) and len(t["feedback"]) > 0


def test_scoring_empty_transcript():
    """Empty transcript returns empty scoring."""
    import asyncio
    result = asyncio.run(scoring.score_session([], "interview"))
    assert result["turns"] == []


def test_session_end_triggers_persistence():
    """Ending a session saves a JSON file to disk."""
    sid = _start_and_talk("ordering")
    res = client.post("/api/session/end", json={"session_id": sid})
    assert res.status_code == 200
    assert res.json()["status"] == "ended"

    saved_path = SESSIONS_DIR / f"{sid}.json"
    assert saved_path.is_file(), f"Expected saved session at {saved_path}"

    import json
    data = json.loads(saved_path.read_text(encoding="utf-8"))
    assert data["session_id"] == sid
    assert "scoring" in data
    assert len(data["messages"]) >= 2  # opening + dialogue turns


def test_summary_endpoint_returns_scoring():
    """GET /api/session/{id}/summary returns transcript + scoring."""
    sid = _start_and_talk("interview")
    client.post("/api/session/end", json={"session_id": sid})

    res = client.get(f"/api/session/{sid}/summary")
    assert res.status_code == 200
    data = res.json()
    assert data["session_id"] == sid
    assert data["scenario_name"]
    assert len(data["turns"]) >= 2
    assert data["scoring"] is not None
    assert len(data["scoring"]["turns"]) >= 1


def test_list_sessions_endpoint():
    """GET /api/sessions returns list of saved sessions."""
    sid = _start_and_talk("meeting")
    client.post("/api/session/end", json={"session_id": sid})

    res = client.get("/api/sessions")
    assert res.status_code == 200
    sessions = res.json()
    assert isinstance(sessions, list)
    assert len(sessions) >= 1
    found = any(s["session_id"] == sid for s in sessions)
    assert found, f"Session {sid} not found in list"


def test_get_saved_session():
    """GET /api/sessions/{id} loads a session from disk."""
    sid = _start_and_talk("ordering")
    client.post("/api/session/end", json={"session_id": sid})

    res = client.get(f"/api/sessions/{sid}")
    assert res.status_code == 200
    data = res.json()
    assert data["session_id"] == sid
    assert data["scoring"] is not None


def test_get_saved_session_404():
    """Non-existent session returns 404."""
    res = client.get("/api/sessions/00000000-0000-0000-0000-000000000000")
    assert res.status_code == 404
