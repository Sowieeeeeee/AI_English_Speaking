from backend.app.core.session_store import session_store


def _start(client, focus=None):
    payload = {"scenario_id": "interview", "mode": "turn"}
    if focus is not None:
        payload["learner_focus"] = focus
    return client.post("/api/session/start", json=payload)


def test_start_session_stores_sanitized_focus(client):
    res = _start(
        client,
        [
            {
                "knowledge_point": "tense.simple_past",
                "wrong_span": "I go\nto the office",
                "suggested_span": "I went to the office",
            },
            {"knowledge_point": "pronunciation", "wrong_span": "x", "suggested_span": "y"},
            {"knowledge_point": "article", "wrong_span": "a apple", "suggested_span": "an apple"},
        ],
    )
    assert res.status_code == 200

    record = session_store.get(res.json()["session_id"])
    assert record.learner_focus == [
        {
            "knowledge_point": "tense.simple_past",
            "knowledge_point_label": "一般过去时",
            "wrong_span": "I go to the office",
            "suggested_span": "I went to the office",
        },
        {
            "knowledge_point": "other",
            "knowledge_point_label": "其他",
            "wrong_span": "x",
            "suggested_span": "y",
        },
        {
            "knowledge_point": "article",
            "knowledge_point_label": "冠词",
            "wrong_span": "a apple",
            "suggested_span": "an apple",
        },
    ]


def test_focus_is_capped_and_invalid_items_dropped(client):
    res = _start(
        client,
        [
            {"knowledge_point": "article", "wrong_span": "a apple", "suggested_span": "an apple"},
            {"knowledge_point": "article", "wrong_span": "a orange", "suggested_span": "an orange"},
            {"knowledge_point": "preposition", "wrong_span": "", "suggested_span": "on Monday"},
            {"knowledge_point": "preposition", "wrong_span": "same", "suggested_span": "same"},
            {"knowledge_point": "collocation", "wrong_span": "do a mistake", "suggested_span": "make a mistake"},
            {
                "knowledge_point": "word_order",
                "wrong_span": "I don't know what is it",
                "suggested_span": "I don't know what it is",
            },
        ],
    )
    record = session_store.get(res.json()["session_id"])
    assert [item["knowledge_point"] for item in record.learner_focus] == [
        "article",
        "collocation",
        "word_order",
    ]


def test_start_without_focus_stores_an_empty_list(client):
    res = _start(client)
    record = session_store.get(res.json()["session_id"])
    assert record.learner_focus == []
