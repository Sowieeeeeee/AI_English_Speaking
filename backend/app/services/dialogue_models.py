from dataclasses import dataclass
from typing import Protocol

from backend.app.services import asr, llm, tts


@dataclass(frozen=True)
class Transcription:
    text: str
    mock: bool
    engine: str


@dataclass(frozen=True)
class Reply:
    text: str
    mock: bool


@dataclass(frozen=True)
class Speech:
    audio: bytes = b""
    mock: bool = True
    mime: str = "audio/mpeg"


class DialogueModels(Protocol):
    async def transcribe(
        self, audio: bytes, mime: str, *, scenario_id: str
    ) -> Transcription: ...

    async def reply(
        self,
        scenario_id: str,
        history: list[dict],
        *,
        scene_context: dict | None,
        context_material: dict | None,
        learner_focus: list[dict] | None = None,
    ) -> Reply: ...

    async def synthesize(
        self,
        text: str,
        *,
        audio_format: str = "mp3",
    ) -> Speech: ...


class ConfiguredDialogueModels:
    async def transcribe(
        self, audio: bytes, mime: str, *, scenario_id: str
    ) -> Transcription:
        text, mock, engine = await asr.transcribe(audio, mime, scenario_id=scenario_id)
        return Transcription(text=text, mock=mock, engine=engine)

    async def reply(
        self,
        scenario_id: str,
        history: list[dict],
        *,
        scene_context: dict | None,
        context_material: dict | None,
        learner_focus: list[dict] | None = None,
    ) -> Reply:
        text, mock = await llm.reply_in_scenario(
            scenario_id,
            history,
            scene_context=scene_context,
            context_material=context_material,
            learner_focus=learner_focus,
        )
        return Reply(text=text, mock=mock)

    async def synthesize(self, text: str, *, audio_format: str = "mp3") -> Speech:
        audio, mock, mime = await tts.synthesize(text, audio_format=audio_format)
        return Speech(audio=audio, mock=mock, mime=mime)
