import json
import time

from tests.helpers import post_start_session


def _receive_until(websocket, event_name: str, limit: int = 12):
    for _ in range(limit):
        event = websocket.receive_json()
        if event.get("event") == event_name:
            return event
    raise AssertionError(f"Did not receive realtime event {event_name!r}")


def test_realtime_websocket_commits_pcm_turn(client):
    session_id = post_start_session(client, "ordering", mode="realtime").json()["session_id"]

    with client.websocket_connect(f"/api/realtime/{session_id}") as websocket:
        ready = websocket.receive_json()
        assert ready["event"] == "ready"
        websocket.send_bytes(b"0" * 500)
        websocket.send_text(json.dumps({"type": "commit"}))

        started = _receive_until(websocket, "turn_started")
        assert started["generation"] == 1
        transcript = _receive_until(websocket, "transcription_final")
        assert transcript["text"]
        reply = _receive_until(websocket, "reply_text")
        assert reply["text"]
        complete = _receive_until(websocket, "turn_complete")
        assert complete["generation"] == 1

    turns = client.get(f"/api/session/{session_id}/transcript").json()["turns"]
    assert [turn["role"] for turn in turns][-2:] == ["user", "assistant"]


def test_realtime_cancel_clears_buffer(client):
    session_id = post_start_session(client, "interview", mode="realtime").json()["session_id"]

    with client.websocket_connect(f"/api/realtime/{session_id}") as websocket:
        assert websocket.receive_json()["event"] == "ready"
        websocket.send_bytes(b"0" * 500)
        websocket.send_text(json.dumps({"type": "cancel"}))
        cancelled = websocket.receive_json()
        assert cancelled["event"] == "cancelled"
        websocket.send_text(json.dumps({"type": "commit"}))
        error = websocket.receive_json()
        assert error["event"] == "error"
        assert error["code"] == "audio_too_short"


def test_realtime_rejects_missing_session(client):
    with client.websocket_connect(
        "/api/realtime/00000000-0000-0000-0000-000000000000"
    ) as websocket:
        event = websocket.receive_json()
        assert event == {"event": "error", "code": "session_unavailable"}
