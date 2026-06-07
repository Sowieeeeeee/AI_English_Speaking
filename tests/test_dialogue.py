import io

from fastapi.testclient import TestClient

from tests.helpers import post_start_session
from backend.app.main import app

client = TestClient(app)

FAKE_AUDIO = b"0" * 500


def _start_session(scenario_id: str = "interview") -> str:
    res = post_start_session(client, scenario_id)
    assert res.status_code == 200
    return res.json()["session_id"]


def test_dialogue_mock_asr():
    session_id = _start_session("ordering")
    res = client.post(
        "/api/dialogue",
        data={"session_id": session_id},
        files={"audio": ("test.webm", io.BytesIO(FAKE_AUDIO), "audio/webm")},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["session_id"] == session_id
    assert data["mock_asr"] is True
    assert data["asr_engine"] == "mock"
    assert "latte" in data["transcript"].lower()
    assert data["assistant_reply"]
    assert data["mock_llm"] is True
    assert data["mock_tts"] is True
    assert data["assistant_audio_base64"] == ""
    assert data["role_label"] == "Waiter"


def test_dialogue_rejects_short_audio():
    session_id = _start_session()
    res = client.post(
        "/api/dialogue",
        data={"session_id": session_id},
        files={"audio": ("tiny.webm", io.BytesIO(b"x"), "audio/webm")},
    )
    assert res.status_code == 400


def test_dialogue_unknown_session():
    res = client.post(
        "/api/dialogue",
        data={"session_id": "00000000-0000-0000-0000-000000000000"},
        files={"audio": ("test.webm", io.BytesIO(FAKE_AUDIO), "audio/webm")},
    )
    assert res.status_code == 404
