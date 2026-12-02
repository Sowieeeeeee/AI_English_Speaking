import json

import pytest

from backend.app.core.session_store import SessionStore, session_store
from tests.helpers import post_start_session


def test_material_and_opening_survive_reopen(client):
    response = post_start_session(
        client,
        "interview",
        context_bytes=b"I build speech recognition models and maintain Python services.",
        context_filename="resume.txt",
    )
    assert response.status_code == 200
    started = response.json()
    session_id = started["session_id"]
    record = SessionStore(session_store.directory).get(session_id)
    assert record is not None
    assert record.context_material["filename"] == "resume.txt"
    assert record.transcript()[0]["text"] == started["opening_reply"]

    resumed = client.post(f"/api/session/{session_id}/resume").json()
    assert resumed["context_loaded"]
    assert resumed["context_filename"] == "resume.txt"
    assert resumed["scene_description"] == started["scene_description"]
    assert resumed["variant_id"] == started["variant_id"]


def test_deleted_session_cannot_be_restored_by_autosave(client):
    session_id = post_start_session(client).json()["session_id"]
    assert client.delete(f"/api/sessions/{session_id}").status_code == 200
    assert client.post(f"/api/session/{session_id}/autosave").status_code == 404
    assert client.post(f"/api/session/{session_id}/resume").status_code == 404
    assert client.get(f"/api/sessions/{session_id}").status_code == 404
    assert client.get("/api/sessions").json() == []


def test_legacy_session_without_material_still_resumes(client):
    session_id = post_start_session(client).json()["session_id"]
    path = session_store.directory / f"{session_id}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["context_material"]
    path.write_text(json.dumps(data), encoding="utf-8")

    resumed = client.post(f"/api/session/{session_id}/resume")
    assert resumed.status_code == 200
    assert resumed.json()["context_loaded"] is False


def test_failed_replacement_preserves_saved_session(tmp_path, monkeypatch):
    store = SessionStore(tmp_path)
    session_id = store.create("ordering", "turn", opening_reply="Hello").session_id
    initial_files = set(tmp_path.iterdir())

    def fail_replace(self, target):
        raise OSError("disk write failed")

    monkeypatch.setattr(type(tmp_path), "replace", fail_replace)
    with pytest.raises(OSError, match="disk write failed"):
        store.end(session_id)

    assert store.get(session_id).ended_at is None
    assert set(tmp_path.iterdir()) == initial_files
