import logging
from contextlib import contextmanager
from dataclasses import dataclass
from threading import Lock
from time import perf_counter
from typing import Awaitable, Callable, Iterator

from starlette.concurrency import run_in_threadpool

from backend.app.core.scenario_catalog import get_scenario
from backend.app.core.session_store import SessionStore, session_store
from backend.app.services.dialogue_models import (
    ConfiguredDialogueModels,
    DialogueModels,
    Reply,
    Speech,
    Transcription,
)

logger = logging.getLogger(__name__)


class TurnInProgress(Exception):
    pass


class ModelStageError(Exception):
    pass


class TurnSuperseded(Exception):
    pass


@dataclass(frozen=True)
class DialogueTurn:
    transcription: Transcription
    reply: Reply
    speech: Speech
    role_label: str
    timings_ms: dict[str, float]


class DialogueTurnService:
    def __init__(self, sessions: SessionStore, models: DialogueModels) -> None:
        self.sessions = sessions
        self.models = models
        self._lock = Lock()
        self._in_flight: set[str] = set()

    @contextmanager
    def _reserve_turn(self, session_id: str) -> Iterator[None]:
        with self._lock:
            if session_id in self._in_flight:
                raise TurnInProgress(session_id)
            self._in_flight.add(session_id)
        try:
            yield
        finally:
            with self._lock:
                self._in_flight.remove(session_id)

    async def run(
        self,
        session_id: str,
        audio: bytes,
        mime: str,
        *,
        audio_format: str = "mp3",
        on_transcription: Callable[[Transcription], Awaitable[None]] | None = None,
        on_reply: Callable[[Reply], Awaitable[None]] | None = None,
        is_current: Callable[[], bool] | None = None,
    ) -> DialogueTurn:
        with self._reserve_turn(session_id):
            record = await run_in_threadpool(self.sessions.require_active, session_id)
            started = perf_counter()
            try:
                transcript = await self.models.transcribe(audio, mime, scenario_id=record.scenario_id)
            except Exception as exc:
                logger.exception("ASR failed for session %s", session_id)
                raise ModelStageError("ASR") from exc
            asr_ms = (perf_counter() - started) * 1000
            if is_current is not None and not is_current():
                raise TurnSuperseded(session_id)
            if on_transcription is not None:
                await on_transcription(transcript)

            await run_in_threadpool(self.sessions.require_active, session_id)
            if is_current is not None and not is_current():
                raise TurnSuperseded(session_id)
            history = record.dialogue_history(limit=19)
            history.append({"role": "user", "text": transcript.text})
            started = perf_counter()
            try:
                reply = await self.models.reply(
                    record.scenario_id,
                    history,
                    scene_context=record.scene_context,
                    context_material=record.context_material,
                    learner_focus=record.learner_focus,
                )
            except Exception as exc:
                logger.exception("LLM failed for session %s", session_id)
                raise ModelStageError("LLM") from exc
            llm_ms = (perf_counter() - started) * 1000
            if is_current is not None and not is_current():
                raise TurnSuperseded(session_id)
            if on_reply is not None:
                await on_reply(reply)

            await run_in_threadpool(self.sessions.require_active, session_id)
            if is_current is not None and not is_current():
                raise TurnSuperseded(session_id)
            speech = Speech()
            started = perf_counter()
            if reply.text.strip():
                try:
                    if audio_format == "mp3":
                        speech = await self.models.synthesize(reply.text)
                    else:
                        speech = await self.models.synthesize(
                            reply.text,
                            audio_format=audio_format,
                        )
                except Exception:
                    logger.exception("TTS failed for session %s", session_id)
            tts_ms = (perf_counter() - started) * 1000

            if is_current is not None and not is_current():
                raise TurnSuperseded(session_id)
            await run_in_threadpool(
                self.sessions.commit_turn,
                session_id,
                transcript.text,
                reply.text,
                mock_asr=transcript.mock,
                asr_engine=transcript.engine,
                mock_llm=reply.mock,
            )
            logger.info(
                "Dialogue turn %s: ASR %.0fms, LLM %.0fms, TTS %.0fms",
                session_id, asr_ms, llm_ms, tts_ms,
            )
            scenario = get_scenario(record.scenario_id)
            role_label = (record.scene_context or {}).get("role_label") or (
                scenario.role_label if scenario else "Assistant"
            )
            return DialogueTurn(
                transcript, reply, speech, str(role_label),
                {"asr_ms": asr_ms, "llm_ms": llm_ms, "tts_ms": tts_ms},
            )


dialogue_turns = DialogueTurnService(session_store, ConfiguredDialogueModels())
