import base64
import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.helpers import post_start_session
from backend.app.core.session_store import session_store
from backend.app.main import app

client = TestClient(app)

FAKE_AUDIO = b"0" * 500
SAMPLE_RESUME = (Path(__file__).parent / "fixtures" / "sample_resume.txt").read_bytes()


def test_session_start_interview_json_backward_compat():
    res = client.post(
        "/api/session/start",
        json={"scenario_id": "interview", "mode": "turn"},
    )
    assert res.status_code == 200
    assert res.json()["scenario_id"] == "interview"


def test_session_start_interview_opening():
    res = post_start_session(client, "interview")
    assert res.status_code == 200
    data = res.json()
    assert data["scenario_id"] == "interview"
    assert data["scenario_name"] == "Job Interview"
    assert data["role_label"] == "Hiring Manager"
    assert data["theme"] == "interview"
    assert data["mode"] == "turn"
    assert "introduce yourself" in data["opening_reply"].lower()
    assert data["context_loaded"] is False
    assert data["context_excerpt"] == ""
    assert data["context_char_count"] == 0


def test_session_start_with_resume_upload():
    res = post_start_session(
        client,
        "interview",
        context_bytes=SAMPLE_RESUME,
        context_filename="resume.txt",
    )
    assert res.status_code == 200
    data = res.json()
    assert data["context_loaded"] is True
    assert data["context_type"] == "resume"
    assert data["context_filename"] == "resume.txt"
    assert "Python" in data["context_preview"]
    assert data["scene_description"]
    assert "Loaded Resume" in data["scene_description"]
    assert data["variant_id"].startswith("upload_")
    assert data["variant_label"]
    assert data["opening_reply"]
    assert data["extraction_method"] == "text"
    assert "Python" in data["context_excerpt"]
    assert data["context_char_count"] > 0


def test_session_start_with_confirmed_context_text_excludes_unselected_marker():
    response = client.post(
        "/api/session/start",
        json={
            "scenario_id": "interview",
            "mode": "turn",
            "context_text": "Selected resume paragraph",
            "context_filename": "resume.txt",
        },
    )
    assert response.status_code == 200
    session_id = response.json()["session_id"]
    record = session_store.get(session_id)
    assert record is not None
    material = record.context_material or {}
    assert "Selected resume paragraph" in material.get("excerpt", "")
    assert "UNSELECTED_MARKER" not in material.get("excerpt", "")


def test_session_start_custom_scenario():
    res = post_start_session(
        client,
        "custom",
        mode="turn",
        custom_description="我在机场柜台询问登机口，航班去纽约。",
    )
    assert res.status_code == 200
    data = res.json()
    assert data["scenario_id"] == "custom"
    assert data["variant_id"] == "custom_user"
    assert data["opening_reply"]
    assert data["scene_description"]
    assert "Your description:" in data["scene_description"]


def test_session_start_custom_with_reference_upload():
    excerpt = b"Flight BA117 to New York departs from Gate 42 at 14:30."
    res = post_start_session(
        client,
        "custom",
        mode="turn",
        custom_description="我在机场问讯处询问去纽约的登机口。",
        context_bytes=excerpt,
        context_filename="gate_info.txt",
    )
    assert res.status_code == 200
    data = res.json()
    assert data["scenario_id"] == "custom"
    assert data["variant_id"] == "custom_user"
    assert data["context_loaded"] is True
    assert data["context_type"] == "reference"
    assert data["context_filename"] == "gate_info.txt"
    assert "Gate 42" in data["context_preview"]
    assert data["extraction_method"] == "text"
    assert "Gate 42" in data["context_excerpt"]
    assert data["context_char_count"] > 0
    assert "Loaded Reference material" in data["scene_description"]
    assert "Your description:" in data["scene_description"]


def test_session_start_custom_requires_description():
    res = client.post(
        "/api/session/start",
        data={"scenario_id": "custom", "mode": "turn"},
    )
    assert res.status_code == 400


def test_session_start_meeting_upload_derives_academic_scene():
    excerpt = (
        b"Research seminar: signal modulation, OFDM, and wireless channel modeling."
    )
    res = post_start_session(
        client,
        "meeting",
        mode="turn",
        context_bytes=excerpt,
        context_filename="slides.txt",
    )
    assert res.status_code == 200
    data = res.json()
    assert data["variant_id"] == "upload_academic_seminar"
    assert "Graduate Research" in data["variant_label"]
    assert data["scene_description"]


def test_session_start_realtime_mode(monkeypatch: pytest.MonkeyPatch):
    from backend.app.api import session as session_api
    from backend.app.core.scenario_variants import get_variant

    monkeypatch.setattr(
        session_api,
        "pick_variant",
        lambda scenario_id, rng=None: get_variant(scenario_id, "italian"),
    )

    res = post_start_session(client, "ordering", mode="realtime")
    assert res.status_code == 200
    data = res.json()
    assert data["mode"] == "realtime"
    assert data["scenario_id"] == "ordering"
    assert data["variant_id"] == "italian"
    assert data["variant_label"] == "Bella Pasta Trattoria"
    assert data["scene_description"]
    assert "Bella Pasta" in data["scene_description"]
    assert data["opening_reply"]
    assert "Bella Pasta" not in data["opening_reply"]
    assert data["mock_opening"] is True


def test_session_start_mobile_pcm16_opening(monkeypatch: pytest.MonkeyPatch):
    from backend.app.api import session as session_api

    seen_formats: list[str] = []

    async def fake_synthesize(text: str, *, audio_format: str = "mp3"):
        seen_formats.append(audio_format)
        return b"\x01\x02", False, "audio/pcm"

    monkeypatch.setattr(session_api.tts, "synthesize", fake_synthesize)
    response = client.post(
        "/api/session/start",
        json={"scenario_id": "ordering", "mode": "realtime", "audio_format": "pcm16"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["opening_audio_mime"] == "audio/pcm"
    assert base64.b64decode(data["opening_audio_base64"]) == b"\x01\x02"
    assert seen_formats == ["pcm16"]


def test_session_resume_mobile_pcm16_opening(monkeypatch: pytest.MonkeyPatch):
    from backend.app.api import session as session_api

    start = post_start_session(client, "ordering", mode="realtime")
    session_id = start.json()["session_id"]
    seen_formats: list[str] = []

    async def fake_synthesize(text: str, *, audio_format: str = "mp3"):
        seen_formats.append(audio_format)
        return b"\x03\x04", False, "audio/pcm"

    monkeypatch.setattr(session_api.tts, "synthesize", fake_synthesize)
    response = client.post(
        f"/api/session/{session_id}/resume",
        json={"audio_format": "pcm16"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["opening_audio_mime"] == "audio/pcm"
    assert base64.b64decode(data["opening_audio_base64"]) == b"\x03\x04"
    assert seen_formats == ["pcm16"]


def test_session_start_ordering_opening():
    res = post_start_session(client, "ordering")
    assert res.status_code == 200
    data = res.json()
    assert "cafe" in data["opening_reply"].lower() or "welcome" in data["opening_reply"].lower()
    assert data["role_label"] == "Waiter"


def test_session_start_meeting_opening():
    res = post_start_session(client, "meeting")
    assert res.status_code == 200
    data = res.json()
    assert data["role_label"] == "Team Lead"
    assert "update" in data["opening_reply"].lower()


def test_session_unknown_scenario():
    res = post_start_session(client, "unknown")
    assert res.status_code == 404


def test_session_transcript_includes_opening_and_dialogue():
    start = post_start_session(client, "interview", mode="realtime")
    session_id = start.json()["session_id"]

    client.post(
        "/api/dialogue",
        data={"session_id": session_id},
        files={"audio": ("test.webm", io.BytesIO(FAKE_AUDIO), "audio/webm")},
    )

    res = client.get(f"/api/session/{session_id}/transcript")
    assert res.status_code == 200
    data = res.json()
    assert data["session_id"] == session_id
    assert data["mode"] == "realtime"
    assert len(data["turns"]) >= 3
    roles = [t["role"] for t in data["turns"]]
    assert roles[0] == "assistant"
    assert "user" in roles
    assert roles.count("assistant") >= 2


def test_session_transcript_unknown_session():
    res = client.get("/api/session/00000000-0000-0000-0000-000000000000/transcript")
    assert res.status_code == 404
