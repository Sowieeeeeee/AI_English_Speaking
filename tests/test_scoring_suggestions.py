import asyncio
import json

from backend.app.services import scoring

TRANSCRIPT = [
    {"role": "assistant", "text": "Tell me about your work.", "kind": "opening"},
    {"role": "user", "text": "Yesterday I go to the office and meet my team."},
    {"role": "assistant", "text": "What did you work on?"},
    {"role": "user", "text": "I write a report about the new plan."},
]

SUGGESTION_FIELDS = (
    "knowledge_point",
    "knowledge_point_label",
    "wrong_span",
    "suggested_span",
)


class _FakeResponse:
    def __init__(self, content: str) -> None:
        self._content = content
        self.is_error = False

    def json(self) -> dict:
        return {"choices": [{"message": {"content": self._content}}]}


class _FakeClient:
    def __init__(self, content: str) -> None:
        self._content = content

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def post(self, url, headers=None, json=None):
        return _FakeResponse(self._content)


def _item(turn_index, wrong, suggested, point):
    return {
        "turn_index": turn_index,
        "grammar": 4,
        "fluency": 7,
        "relevance": 8,
        "vocabulary": 7,
        "overall": 6,
        "feedback": "Watch the past tense.",
        "correction": "Yesterday I went to the office and met my team.",
        "knowledge_point": point,
        "wrong_span": wrong,
        "suggested_span": suggested,
    }


def _run_llm_scoring(monkeypatch, items):
    monkeypatch.setattr(scoring, "_effective_llm_key", lambda: "test-key")
    monkeypatch.setattr(
        scoring.httpx,
        "AsyncClient",
        lambda **kwargs: _FakeClient(json.dumps(items)),
    )
    user_turns = scoring._user_turns_from_transcript(TRANSCRIPT)
    return asyncio.run(scoring._llm_scoring(user_turns, "interview"))


def test_verified_suggestion_is_kept_with_its_label(monkeypatch):
    result = _run_llm_scoring(
        monkeypatch,
        [
            _item(1, "I go to the office", "I went to the office", "tense.simple_past"),
            _item(3, "I write a report", "I wrote a report", "tense.simple_past"),
            {"summary_audio_text": "Nice work.", "keywords": ["office"]},
        ],
    )
    assert result["status"] == "completed"
    first = result["turns"][0]
    assert first["turn_index"] == 1
    assert first["knowledge_point"] == "tense.simple_past"
    assert first["knowledge_point_label"] == "一般过去时"
    assert first["wrong_span"] == "I go to the office"
    assert first["suggested_span"] == "I went to the office"


def test_suggestion_quoting_text_the_learner_never_said_is_dropped(monkeypatch):
    result = _run_llm_scoring(
        monkeypatch,
        [
            _item(1, "I goes to the office", "I went to the office", "tense.simple_past"),
            {"summary_audio_text": "", "keywords": []},
        ],
    )
    turn = result["turns"][0]
    assert turn["turn_index"] == 1
    assert turn["feedback"]
    for field in SUGGESTION_FIELDS:
        assert field not in turn


def test_suggestion_for_a_non_learner_turn_is_dropped(monkeypatch):
    result = _run_llm_scoring(
        monkeypatch,
        [
            _item(0, "Tell me about your work.", "Tell me about your job.", "vocabulary"),
            {"summary_audio_text": "", "keywords": []},
        ],
    )
    for field in SUGGESTION_FIELDS:
        assert field not in result["turns"][0]


def test_suggestion_without_echoed_turn_index_is_dropped(monkeypatch):
    item = _item(1, "I go to the office", "I went to the office", "tense.simple_past")
    item.pop("turn_index")
    result = _run_llm_scoring(monkeypatch, [item, {"summary_audio_text": "", "keywords": []}])
    for field in SUGGESTION_FIELDS:
        assert field not in result["turns"][0]


def test_unknown_knowledge_point_falls_back_to_other(monkeypatch):
    result = _run_llm_scoring(
        monkeypatch,
        [
            _item(1, "I go to the office", "I went to the office", "pronunciation"),
            {"summary_audio_text": "", "keywords": []},
        ],
    )
    assert result["turns"][0]["knowledge_point"] == "other"
    assert result["turns"][0]["knowledge_point_label"] == "其他"


def test_extra_items_without_a_learner_turn_are_dropped(monkeypatch):
    result = _run_llm_scoring(
        monkeypatch,
        [
            _item(1, "I go to the office", "I went to the office", "tense.simple_past"),
            _item(3, "I write a report", "I wrote a report", "tense.simple_past"),
            _item(9, "ghost", "ghost", "other"),
            {"summary_audio_text": "", "keywords": []},
        ],
    )
    assert len(result["turns"]) == 2


def test_reordered_scoring_items_keep_their_echoed_turn_and_suggestion(monkeypatch):
    result = _run_llm_scoring(
        monkeypatch,
        [
            _item(3, "I write a report", "I wrote a report", "tense.simple_past"),
            _item(1, "I go to the office", "I went to the office", "tense.simple_past"),
            {"summary_audio_text": "", "keywords": []},
        ],
    )

    assert [turn["turn_index"] for turn in result["turns"]] == [3, 1]
    assert result["turns"][0]["wrong_span"] == "I write a report"
    assert result["turns"][1]["wrong_span"] == "I go to the office"


def test_mock_scoring_never_produces_suggestions():
    user_turns = scoring._user_turns_from_transcript(TRANSCRIPT)
    result = scoring._mock_scoring(user_turns, "interview")
    for turn in result["turns"]:
        for field in SUGGESTION_FIELDS:
            assert field not in turn
