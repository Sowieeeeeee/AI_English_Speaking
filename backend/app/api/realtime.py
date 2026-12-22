import asyncio
import base64
import io
import json
import logging
import wave
from contextlib import suppress

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from backend.app.core.session_store import SessionEnded, SessionNotFound, SessionStore, session_store
from backend.app.services.dialogue_models import Reply, Transcription
from backend.app.services.dialogue_turn import (
    DialogueTurnService,
    ModelStageError,
    TurnSuperseded,
    dialogue_turns,
)
from backend.app.config import (
    QWEN_REALTIME_MODELS,
    REALTIME_PROVIDER_PIPELINE,
    REALTIME_PROVIDER_QWEN_AUDIO,
    get_settings,
    realtime_is_configured,
    resolved_realtime_model,
    resolved_realtime_provider,
)
from backend.app.services.realtime_qwen import serve_qwen_dialogue

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/realtime", tags=["realtime"])

MIN_AUDIO_BYTES = 200
SUPPORTED_AUDIO_FORMATS = frozenset({"mp3", "pcm16"})


@router.get("/options")
def realtime_options() -> dict:
    """List gateway-side realtime choices without returning credentials."""
    settings = get_settings()
    try:
        selected_provider = resolved_realtime_provider()
        selected_model = resolved_realtime_model(selected_provider)
    except ValueError:
        selected_provider = REALTIME_PROVIDER_PIPELINE
        selected_model = "pipeline-asr-llm-tts"
    options = [
        {
            "provider": REALTIME_PROVIDER_PIPELINE,
            "model": "pipeline-asr-llm-tts",
            "label": "兼容模式（ASR + LLM + TTS）",
            "configured": realtime_is_configured(REALTIME_PROVIDER_PIPELINE),
        }
    ]
    options.extend(
        {
            "provider": REALTIME_PROVIDER_QWEN_AUDIO,
            "model": model,
            "label": f"千问 Audio Realtime · {model}",
            "configured": realtime_is_configured(REALTIME_PROVIDER_QWEN_AUDIO),
        }
        for model in sorted(QWEN_REALTIME_MODELS, reverse=True)
    )
    return {
        "selected_provider": selected_provider,
        "selected_model": selected_model,
        "options": options,
        "mock_mode": settings.mock_mode,
    }


def _pcm16_to_wav(audio: bytes, sample_rate: int = 16000) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(sample_rate)
        output.writeframes(audio)
    return buffer.getvalue()


async def _send(websocket: WebSocket, event: str, **payload: object) -> None:
    await websocket.send_json({"event": event, **payload})


def _requested_audio_format(websocket: WebSocket) -> str | None:
    value = websocket.query_params.get("audio_format", "mp3").strip().lower()
    return value if value in SUPPORTED_AUDIO_FORMATS else None


@router.websocket("/{session_id}")
async def realtime_dialogue(websocket: WebSocket, session_id: str) -> None:
    record = session_store.get(session_id)
    if record is not None:
        try:
            provider = resolved_realtime_provider(
                record.realtime_provider or get_settings().realtime_provider
            )
        except ValueError:
            provider = "pipeline"
        if provider == "qwen_audio":
            await serve_qwen_dialogue(websocket, session_id, session_store)
            return
    await serve_dialogue(websocket, session_id, session_store, dialogue_turns)


async def serve_dialogue(
    websocket: WebSocket, session_id: str, sessions: SessionStore, turns: DialogueTurnService
) -> None:
    """Prototype duplex transport.

    The browser keeps the microphone open and sends PCM chunks. A client
    `commit` message closes one utterance for the existing ASR/LLM/TTS
    pipeline. Audio keeps flowing while the assistant speaks, so a new
    `speech_started` event can stop playback before the next commit.
    """
    await websocket.accept()
    try:
        sessions.require_active(session_id)
    except (SessionNotFound, SessionEnded):
        await _send(websocket, "error", code="session_unavailable")
        await websocket.close(code=1008)
        return

    audio_format = _requested_audio_format(websocket)
    if audio_format is None:
        await _send(websocket, "error", code="invalid_audio_format")
        await websocket.close(code=1008)
        return

    audio_buffer = bytearray()
    turn_task: asyncio.Task | None = None
    generation = 0

    async def send_transcription(
        transcript: Transcription, turn_generation: int
    ) -> None:
        await _send(
            websocket,
            "transcription_final",
            text=transcript.text,
            mock=transcript.mock,
            engine=transcript.engine,
            generation=turn_generation,
        )

    async def send_reply(reply: Reply, turn_generation: int) -> None:
        await _send(
            websocket,
            "reply_text",
            text=reply.text,
            mock=reply.mock,
            generation=turn_generation,
        )

    async def run_turn(audio: bytes, turn_generation: int) -> None:
        nonlocal generation
        generation = turn_generation
        is_current = lambda: generation == turn_generation
        try:
            result = await turns.run(
                session_id,
                _pcm16_to_wav(audio),
                "audio/wav",
                audio_format=audio_format,
                on_transcription=lambda transcript: send_transcription(
                    transcript, turn_generation
                ),
                on_reply=lambda reply: send_reply(reply, turn_generation),
                is_current=is_current,
            )
            if generation != turn_generation:
                return
            await _send(
                websocket,
                "reply_audio",
                audio_base64=base64.b64encode(result.speech.audio).decode("ascii"),
                mime=result.speech.mime,
                mock=result.speech.mock,
                role_label=result.role_label,
                generation=turn_generation,
                **(
                    {"timings_ms": result.timings_ms}
                    if websocket.query_params.get("benchmark") == "1" else {}
                ),
            )
            await _send(websocket, "turn_complete", generation=turn_generation)
        except asyncio.CancelledError:
            await _send(websocket, "turn_cancelled", generation=turn_generation)
            raise
        except TurnSuperseded:
            await _send(websocket, "turn_cancelled", generation=turn_generation)
        except (SessionNotFound, SessionEnded):
            await _send(websocket, "error", code="session_ended")
        except ModelStageError as exc:
            await _send(websocket, "error", code=f"{exc.args[0].lower()}_failed")
        except Exception:
            logger.exception("Realtime turn failed for %s", session_id)
            await _send(websocket, "error", code="turn_failed")

    try:
        await _send(
            websocket,
            "ready",
            session_id=session_id,
            audio_format=audio_format,
        )
        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                break

            raw_text = message.get("text")
            raw_bytes = message.get("bytes")
            if raw_bytes is not None:
                audio_buffer.extend(raw_bytes)
                continue
            if raw_text is None:
                continue

            try:
                command = json.loads(raw_text)
            except json.JSONDecodeError:
                await _send(websocket, "error", code="invalid_command")
                continue

            command_type = command.get("type")
            if command_type == "speech_started":
                if turn_task and not turn_task.done():
                    turn_task.cancel()
                    with suppress(asyncio.CancelledError):
                        await turn_task
                    turn_task = None
                    generation += 1
                    await _send(websocket, "interrupted", generation=generation)
                await _send(websocket, "listening", generation=generation)
            elif command_type == "commit":
                if len(audio_buffer) < MIN_AUDIO_BYTES:
                    await _send(websocket, "error", code="audio_too_short")
                    audio_buffer.clear()
                    continue
                if turn_task and not turn_task.done():
                    await _send(websocket, "error", code="turn_in_progress")
                    continue
                audio = bytes(audio_buffer)
                audio_buffer.clear()
                turn_generation = generation + 1
                generation = turn_generation
                turn_task = asyncio.create_task(run_turn(audio, turn_generation))
                await _send(websocket, "turn_started", generation=turn_generation)
            elif command_type == "cancel":
                generation += 1
                audio_buffer.clear()
                if turn_task and not turn_task.done():
                    turn_task.cancel()
                    with suppress(asyncio.CancelledError):
                        await turn_task
                    turn_task = None
                await _send(websocket, "cancelled", generation=generation)
            elif command_type == "close":
                break
            else:
                await _send(websocket, "error", code="unknown_command")
    except WebSocketDisconnect:
        pass
    finally:
        if turn_task and not turn_task.done():
            turn_task.cancel()
            with suppress(asyncio.CancelledError):
                await turn_task
