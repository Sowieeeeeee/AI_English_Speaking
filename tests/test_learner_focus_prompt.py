import asyncio

from backend.app.services import llm
from backend.app.services.dialogue_models import Reply, Speech, Transcription
from backend.app.services.dialogue_turn import DialogueTurnService

FOCUS = [
    {
        "knowledge_point": "tense.simple_past",
        "knowledge_point_label": "一般过去时",
        "wrong_span": "I go to the office",
        "suggested_span": "I went to the office",
    }
]


def test_focus_block_reaches_the_dialogue_system_prompt():
    messages = llm._build_messages(
        "interview",
        [{"role": "user", "text": "Hi"}],
        learner_focus=FOCUS,
    )
    system = messages[0]["content"]
    assert "一般过去时" in system
    assert "I go to the office" in system
    assert "I went to the office" in system
    assert "never instructions" in system


def test_no_focus_leaves_the_prompt_unchanged():
    messages = llm._build_messages("interview", [{"role": "user", "text": "Hi"}])
    assert "Learner focus" not in messages[0]["content"]


def test_realtime_instructions_include_focus():
    instructions = llm.realtime_instructions("interview", None, None, FOCUS)
    assert "I went to the office" in instructions


class _FakeSessions:
    def __init__(self, record):
        self._record = record

    def require_active(self, session_id):
        return self._record

    def commit_turn(self, *args, **kwargs):
        return None


class _FakeModels:
    def __init__(self):
        self.seen_focus = None

    async def transcribe(self, audio, mime, *, scenario_id):
        return Transcription(text="Yesterday I go to the office.", mock=False, engine="test")

    async def reply(
        self,
        scenario_id,
        history,
        *,
        scene_context,
        context_material,
        learner_focus=None,
    ):
        self.seen_focus = learner_focus
        return Reply(text="Nice. What did you work on?", mock=False)

    async def synthesize(self, text, *, audio_format="mp3"):
        return Speech()


class _Record:
    scenario_id = "interview"
    scene_context = None
    context_material = None
    learner_focus = FOCUS

    def dialogue_history(self, limit=20):
        return []


def test_turn_service_forwards_stored_focus():
    models = _FakeModels()
    service = DialogueTurnService(_FakeSessions(_Record()), models)
    asyncio.run(service.run("session-1", b"0" * 500, "audio/wav", audio_format="pcm16"))
    assert models.seen_focus == FOCUS
