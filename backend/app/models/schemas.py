from typing import Literal

from pydantic import BaseModel, Field


class ContextUploadInfo(BaseModel):
    enabled: bool = True
    context_type: str = ""
    label: str = ""
    hint: str = ""
    accept: str = ".txt,.md,.pdf"


class Scenario(BaseModel):
    id: str
    name: str
    description: str
    role_label: str
    theme: str
    opening_preview: str = Field(
        description="Short preview of the scenario opening line.",
    )
    context_upload: ContextUploadInfo | None = None
    is_custom: bool = False


PracticeMode = Literal["turn", "realtime"]


class LearnerFocusItem(BaseModel):
    knowledge_point: str = ""
    wrong_span: str = ""
    suggested_span: str = ""


class SessionStartRequest(BaseModel):
    scenario_id: str = Field(..., examples=["interview"])
    mode: PracticeMode = Field(
        default="turn",
        description="turn: show transcript per turn; realtime: hide text during practice.",
    )
    audio_format: Literal["mp3", "pcm16"] = Field(
        default="mp3",
        description="Realtime opening audio format. Mobile clients request pcm16.",
    )
    custom_scene_description: str = Field(
        default="",
        description="Required when scenario_id is custom.",
    )
    custom_ai_role: str = Field(default="", description="Optional AI role for custom scenario.")
    custom_user_role: str = Field(default="", description="Optional learner role for custom scenario.")
    context_text: str = Field(
        default="",
        description="User-confirmed material excerpt. Only this selection is stored and sent to dialogue models.",
    )
    context_filename: str = Field(default="", description="Original material filename for citation only.")
    realtime_provider: str = Field(
        default="",
        description="Optional realtime provider override. Empty uses the gateway default.",
    )
    realtime_model: str = Field(
        default="",
        description="Optional realtime model override. Empty uses the provider default.",
    )
    learner_focus: list[LearnerFocusItem] = Field(
        default_factory=list,
        description="Learner-confirmed past mistakes to practise. Sanitized server-side.",
    )


class SessionStartResponse(BaseModel):
    session_id: str
    scenario_id: str
    scenario_name: str
    role_label: str
    theme: str
    mode: PracticeMode
    opening_reply: str
    practice_hint: str
    variant_id: str = ""
    variant_label: str = ""
    variant_label_zh: str = ""
    scene_hint: str = ""
    scene_description: str = Field(
        default="",
        description="Full environment text for on-screen display only (not spoken).",
    )
    mock_opening: bool = False
    opening_audio_base64: str = ""
    opening_audio_mime: str = "audio/mpeg"
    context_loaded: bool = False
    context_type: str = ""
    context_filename: str = ""
    context_preview: str = ""
    context_excerpt: str = Field(
        default="",
        description="Full extracted text for on-screen reference panel (truncated server-side).",
    )
    context_char_count: int = 0
    extraction_method: str = Field(
        default="",
        description="How context text was extracted: text or ocr.",
    )
    context_has_structure: bool = False
    context_page_count: int = 0
    context_outline: str = Field(
        default="",
        description="Compact page/section outline when structured material is available.",
    )
    resume_session_id: str = Field(
        default="",
        description="Non-empty when an unfinished session exists for this scenario.",
    )
    realtime_provider: str = "pipeline"
    realtime_model: str = "pipeline-asr-llm-tts"


class TranscriptTurn(BaseModel):
    role: str
    text: str
    at: str = ""
    kind: str | None = None


class TranscriptResponse(BaseModel):
    session_id: str
    scenario_id: str
    scenario_name: str
    role_label: str
    mode: PracticeMode
    turns: list[TranscriptTurn]


class SessionEndRequest(BaseModel):
    session_id: str


class SessionResumeRequest(BaseModel):
    audio_format: Literal["mp3", "pcm16"] = "mp3"


class ScoreDetail(BaseModel):
    turn_index: int
    grammar: int = Field(ge=1, le=10)
    fluency: int = Field(ge=1, le=10)
    relevance: int = Field(ge=1, le=10)
    vocabulary: int = Field(ge=1, le=10)
    overall: int = Field(ge=1, le=10)
    feedback: str = ""
    correction: str = ""
    has_chinese: bool = False
    knowledge_point: str = ""
    knowledge_point_label: str = ""
    wrong_span: str = ""
    suggested_span: str = ""


class TurnScore(BaseModel):
    status: str = "completed"
    error: str = ""
    scored_at: str = ""
    mock: bool = True
    turns: list[ScoreDetail] = []
    summary_audio_text: str = ""
    keywords: list[str] = []


class SessionSummaryResponse(BaseModel):
    session_id: str
    scenario_id: str
    scenario_name: str
    role_label: str
    mode: PracticeMode
    turns: list[TranscriptTurn]
    scoring: TurnScore | None = None
    context_loaded: bool = False
    context_filename: str = ""


class SessionListItem(BaseModel):
    session_id: str
    scenario_id: str
    mode: str
    created_at: str = ""
    ended_at: str = ""
    turn_count: int = 0
    has_scoring: bool = False


class DialogueResponse(BaseModel):
    session_id: str
    transcript: str
    assistant_reply: str = ""
    role_label: str = ""
    mock_asr: bool = Field(
        description="True when transcript comes from mock ASR (no cloud call)."
    )
    mock_llm: bool = Field(
        default=True,
        description="True when assistant reply comes from mock LLM.",
    )
    asr_engine: str = Field(
        default="mock",
        description="mock | qwen | whisper",
    )
    assistant_audio_base64: str = Field(
        default="",
        description="Base64-encoded MP3 of assistant_reply when TTS is available.",
    )
    assistant_audio_mime: str = Field(
        default="audio/mpeg",
        description="MIME type of assistant_audio_base64.",
    )
    mock_tts: bool = Field(
        default=True,
        description="True when no CosyVoice audio was synthesized (mock or fallback).",
    )
