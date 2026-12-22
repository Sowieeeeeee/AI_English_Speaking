from backend.app.core.session_store import session_store
from tests.helpers import post_start_session


def _seed_scoring(session_id: str, turns: list[dict]) -> None:
    session_store.replace_scoring(
        session_id,
        {
            "status": "completed",
            "error": "",
            "scored_at": "",
            "mock": False,
            "turns": turns,
            "summary_audio_text": "",
            "keywords": [],
        },
    )


def _score(**extra) -> dict:
    base = {
        "turn_index": 1,
        "grammar": 4,
        "fluency": 7,
        "relevance": 8,
        "vocabulary": 7,
        "overall": 6,
        "feedback": "Watch the past tense.",
        "correction": "Yesterday I went to the office.",
        "has_chinese": False,
    }
    base.update(extra)
    return base


def test_summary_passes_verified_suggestion_fields(client):
    sid = post_start_session(client, "interview").json()["session_id"]
    client.post("/api/session/end", json={"session_id": sid})
    _seed_scoring(
        sid,
        [
            _score(
                knowledge_point="tense.simple_past",
                knowledge_point_label="一般过去时",
                wrong_span="I go to the office",
                suggested_span="I went to the office",
            )
        ],
    )

    data = client.get(f"/api/session/{sid}/summary").json()
    score = data["scoring"]["turns"][0]
    assert score["knowledge_point"] == "tense.simple_past"
    assert score["knowledge_point_label"] == "一般过去时"
    assert score["wrong_span"] == "I go to the office"
    assert score["suggested_span"] == "I went to the office"


def test_summary_defaults_suggestion_fields_to_empty(client):
    sid = post_start_session(client, "interview").json()["session_id"]
    client.post("/api/session/end", json={"session_id": sid})
    _seed_scoring(sid, [_score()])

    score = client.get(f"/api/session/{sid}/summary").json()["scoring"]["turns"][0]
    assert score["knowledge_point"] == ""
    assert score["knowledge_point_label"] == ""
    assert score["wrong_span"] == ""
    assert score["suggested_span"] == ""
