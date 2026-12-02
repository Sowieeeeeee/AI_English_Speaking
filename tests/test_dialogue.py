import asyncio
import io

import pytest
from fastapi.testclient import TestClient

from backend.app.core.session_store import SessionEnded, SessionStore
from backend.app.services import llm, tts
from backend.app.services.dialogue_models import Reply, Transcription
from backend.app.services.dialogue_turn import DialogueTurnService, TurnInProgress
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


def test_failed_llm_leaves_no_partial_turn_and_allows_retry(monkeypatch):
    session_id = _start_session()

    async def fail_llm(*args, **kwargs):
        raise RuntimeError("upstream error")

    with monkeypatch.context() as patch:
        patch.setattr(llm, "reply_in_scenario", fail_llm)
        response = client.post(
            "/api/dialogue",
            data={"session_id": session_id},
            files={"audio": ("test.webm", FAKE_AUDIO, "audio/webm")},
        )
        assert response.status_code == 502
        turns = client.get(f"/api/session/{session_id}/transcript").json()["turns"]
        assert [turn["role"] for turn in turns] == ["assistant"]

    response = client.post(
        "/api/dialogue",
        data={"session_id": session_id},
        files={"audio": ("test.webm", FAKE_AUDIO, "audio/webm")},
    )
    assert response.status_code == 200
    turns = client.get(f"/api/session/{session_id}/transcript").json()["turns"]
    assert [turn["role"] for turn in turns] == ["assistant", "user", "assistant"]


def test_tts_failure_keeps_turn_and_returns_browser_fallback(monkeypatch):
    session_id = _start_session()

    async def fail_tts(text):
        raise RuntimeError("unavailable")

    monkeypatch.setattr(tts, "synthesize", fail_tts)
    response = client.post(
        "/api/dialogue",
        data={"session_id": session_id},
        files={"audio": ("test.webm", FAKE_AUDIO, "audio/webm")},
    )
    assert response.status_code == 200
    assert response.json()["mock_tts"] is True
    assert response.json()["assistant_audio_base64"] == ""
    summary = client.get(f"/api/session/{session_id}/summary").json()
    assert summary["turns"][-1]["text"] == response.json()["assistant_reply"]


def test_ending_session_rejects_in_flight_turn(tmp_path):
    async def run():
        speaking = asyncio.Event()
        release = asyncio.Event()

        class PausedModels:
            async def transcribe(self, audio, mime, *, scenario_id):
                return Transcription("Hello", True, "mock")

            async def reply(self, scenario_id, history, **context):
                speaking.set()
                await release.wait()
                return Reply("Good morning", True)

            async def synthesize(self, text):
                pytest.fail("An ended session should not begin TTS")

        store = SessionStore(tmp_path)
        session_id = store.create("ordering", "turn", opening_reply="Welcome").session_id
        service = DialogueTurnService(store, PausedModels())
        turn = asyncio.create_task(service.run(session_id, FAKE_AUDIO, "audio/webm"))
        await asyncio.wait_for(speaking.wait(), timeout=3)
        with pytest.raises(TurnInProgress):
            await service.run(session_id, FAKE_AUDIO, "audio/webm")
        store.end(session_id)
        release.set()
        with pytest.raises(SessionEnded):
            await turn
        assert len(store.get(session_id).messages) == 1

    asyncio.run(run())
