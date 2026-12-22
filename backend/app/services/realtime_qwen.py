"""Qwen-Audio-Realtime bridge for the mobile FastAPI gateway.

The mobile protocol stays provider-neutral. This module owns the upstream
Qwen WebSocket, keeps the API key on the server, and converts Qwen's 24 kHz
PCM response to the 16 kHz PCM contract used by the current mobile player.
"""

import asyncio
import base64
import json
import logging
import math
import struct
from dataclasses import dataclass
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

from fastapi import WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidHandshake, InvalidStatus

from backend.app.config import (
    REALTIME_PROVIDER_QWEN_AUDIO,
    Settings,
    get_settings,
    resolved_realtime_model,
    resolved_realtime_provider,
)
from backend.app.core.session_store import SessionEnded, SessionNotFound, SessionRecord, SessionStore
from backend.app.services.llm import realtime_instructions
from backend.app.services.spoken_text import sanitize_for_speech

logger = logging.getLogger(__name__)

QWEN_REALTIME_DEFAULT_HOST = "dashscope.aliyuncs.com"
QWEN_REALTIME_PATH = "/api-ws/v1/realtime"
QWEN_INPUT_RATE = 16_000
QWEN_OUTPUT_RATE = 24_000
MOBILE_OUTPUT_RATE = 16_000
MIN_AUDIO_BYTES = 200


class QwenRealtimeConfigError(ValueError):
    pass


def _is_allowed_host(host: str) -> bool:
    host = host.lower().rstrip(".")
    if host in {
        "dashscope.aliyuncs.com",
        "dashscope-intl.aliyuncs.com",
    }:
        return True
    return host.endswith(".cn-beijing.maas.aliyuncs.com") or host.endswith(
        ".ap-southeast-1.maas.aliyuncs.com"
    )


def _candidate_host(settings: Settings) -> str:
    candidates = [settings.realtime_base_url, settings.asr_base_url, settings.llm_base_url]
    for raw in candidates:
        if not raw.strip():
            continue
        parsed = urlsplit(raw.strip())
        host = (parsed.hostname or "").lower().rstrip(".")
        if host and _is_allowed_host(host):
            return host
    return QWEN_REALTIME_DEFAULT_HOST


def qwen_realtime_endpoint(settings: Settings, model: str) -> str:
    """Build a single official Qwen realtime endpoint with one model query."""
    raw = settings.realtime_base_url.strip()
    if raw:
        parsed = urlsplit(raw)
        host = (parsed.hostname or "").lower().rstrip(".")
        if parsed.scheme != "wss" or not host or not _is_allowed_host(host):
            raise QwenRealtimeConfigError("REALTIME_BASE_URL must be an official wss endpoint")
        if parsed.username or parsed.password or parsed.fragment or parsed.port:
            raise QwenRealtimeConfigError("REALTIME_BASE_URL cannot contain credentials, port, or fragment")
        if parsed.path not in ("", QWEN_REALTIME_PATH):
            raise QwenRealtimeConfigError("REALTIME_BASE_URL must end at /api-ws/v1/realtime")
        if parse_qs(parsed.query):
            raise QwenRealtimeConfigError("REALTIME_BASE_URL must not contain a query string")
    else:
        host = _candidate_host(settings)
    return urlunsplit(("wss", host, QWEN_REALTIME_PATH, urlencode({"model": model}), ""))


def _effective_key(settings: Settings) -> str:
    return (
        settings.realtime_api_key
        or settings.llm_api_key
        or settings.asr_api_key
        or ""
    ).strip()


def _turn_detection(settings: Settings) -> dict | None:
    value = settings.realtime_turn_detection.strip().lower().replace("-", "_")
    if value in {"", "push_to_talk", "manual", "none"}:
        return None
    if value not in {"server_vad", "smart_turn", "smart_turn_v2"}:
        raise QwenRealtimeConfigError(
            "REALTIME_TURN_DETECTION must be push_to_talk, server_vad, smart_turn, or smart_turn_v2"
        )
    detection = {"type": value}
    if value == "server_vad":
        detection["silence_duration_ms"] = 700
    return detection


def qwen_session_update(settings: Settings, record: SessionRecord, model: str) -> dict:
    """Return the reviewed Qwen 3.x audio realtime session configuration."""
    return {
        "type": "session.update",
        "session": {
            "modalities": ["text", "audio"],
            "voice": settings.realtime_voice.strip() or "longanqian_v3.1",
            "instructions": realtime_instructions(
                record.scenario_id,
                record.scene_context,
                record.context_material,
                learner_focus=record.learner_focus,
            ),
            "input_audio_format": "pcm",
            "output_audio_format": "pcm",
            "input_audio_transcription": {"language": "en"},
            "output_audio": {"language": "en"},
            "turn_detection": _turn_detection(settings),
            "max_history_turns": 20,
        },
    }


def qwen_headers(settings: Settings) -> dict[str, str]:
    key = _effective_key(settings)
    if not key:
        raise QwenRealtimeConfigError("Qwen realtime API key is not configured")
    headers = {"Authorization": f"Bearer {key}"}
    workspace = settings.realtime_workspace_id.strip()
    if workspace:
        headers["X-DashScope-WorkSpace"] = workspace
    return headers


class Pcm24To16Resampler:
    """Small streaming linear resampler for Qwen's fixed 24 kHz output."""

    def __init__(self) -> None:
        self._samples: list[int] = []
        self._base_index = 0
        self._next_position = 0.0
        self._step = QWEN_OUTPUT_RATE / MOBILE_OUTPUT_RATE

    def feed(self, data: bytes) -> bytes:
        if len(data) % 2:
            raise ValueError("Qwen PCM audio must contain complete 16-bit samples")
        if data:
            self._samples.extend(struct.unpack(f"<{len(data) // 2}h", data))
        return self._produce(final=False)

    def flush(self) -> bytes:
        result = self._produce(final=True)
        self._samples.clear()
        self._base_index = 0
        self._next_position = 0.0
        return result

    def _produce(self, *, final: bool) -> bytes:
        if not self._samples:
            return b""
        last_index = self._base_index + len(self._samples) - 1
        last_position = last_index if final else last_index - 1
        output: list[int] = []
        while self._next_position <= last_position:
            relative = self._next_position - self._base_index
            index = max(0, int(math.floor(relative)))
            fraction = relative - index
            first = self._samples[index]
            second = self._samples[min(index + 1, len(self._samples) - 1)]
            sample = round(first + (second - first) * fraction)
            output.append(max(-32768, min(32767, sample)))
            self._next_position += self._step

        if not output:
            return b""
        keep_from = max(self._base_index, int(math.floor(self._next_position)) - 1)
        drop = keep_from - self._base_index
        if drop > 0:
            del self._samples[:drop]
            self._base_index = keep_from
        return struct.pack(f"<{len(output)}h", *output)


@dataclass
class _Turn:
    generation: int
    audio_bytes: int
    user_text: str = ""
    assistant_text: str = ""
    assistant_text_deltas: list[str] | None = None
    resampler: Pcm24To16Resampler | None = None

    def __post_init__(self) -> None:
        if self.assistant_text_deltas is None:
            self.assistant_text_deltas = []
        if self.resampler is None:
            self.resampler = Pcm24To16Resampler()


async def _send(websocket: WebSocket, event: str, **payload: object) -> None:
    await websocket.send_json({"event": event, **payload})


def _provider_error_code(message: dict) -> str:
    error = message.get("error") if isinstance(message.get("error"), dict) else message
    values = {
        str(error.get(field, "")).lower()
        for field in ("type", "code", "message")
        if isinstance(error, dict)
    }
    if any("auth" in value or "api" in value or "forbidden" in value for value in values):
        return "provider_auth"
    if any(
        marker in value
        for value in values
        for marker in ("quota", "thrott", "rate_limit", "429", "arrearage")
    ):
        return "provider_quota"
    return "provider_error"


def _decode_provider_audio(value: object) -> bytes:
    if not isinstance(value, str) or not value:
        return b""
    try:
        return base64.b64decode(value, validate=True)
    except (ValueError, TypeError):
        return b""


def _response_text(message: dict) -> str:
    response = message.get("response")
    if not isinstance(response, dict):
        return ""
    output = response.get("output")
    if not isinstance(output, list):
        return ""
    parts: list[str] = []
    for item in output:
        if not isinstance(item, dict):
            continue
        content = item.get("content")
        if not isinstance(content, list):
            continue
        for part in content:
            if not isinstance(part, dict):
                continue
            text = part.get("transcript") or part.get("text")
            if isinstance(text, str) and text.strip():
                parts.append(text.strip())
    return " ".join(parts).strip()


async def _read_client(websocket: WebSocket, queue: asyncio.Queue[dict]) -> None:
    try:
        while True:
            message = await websocket.receive()
            await queue.put(message)
            if message.get("type") == "websocket.disconnect":
                return
    except WebSocketDisconnect:
        await queue.put({"type": "websocket.disconnect"})


async def serve_qwen_dialogue(
    websocket: WebSocket,
    session_id: str,
    sessions: SessionStore,
) -> None:
    """Proxy one mobile websocket to Qwen-Audio-Realtime."""
    await websocket.accept()
    try:
        record = sessions.require_active(session_id)
    except (SessionNotFound, SessionEnded):
        await _send(websocket, "error", code="session_unavailable")
        await websocket.close(code=1008)
        return

    settings = get_settings()
    try:
        provider = resolved_realtime_provider(record.realtime_provider or settings.realtime_provider)
        model = resolved_realtime_model(provider, record.realtime_model or settings.realtime_model)
        if provider != REALTIME_PROVIDER_QWEN_AUDIO:
            raise QwenRealtimeConfigError("Session is not configured for Qwen realtime")
        endpoint = qwen_realtime_endpoint(settings, model)
        headers = qwen_headers(settings)
        update = qwen_session_update(settings, record, model)
    except (ValueError, QwenRealtimeConfigError) as exc:
        await _send(websocket, "error", code="realtime_config")
        await websocket.close(code=1011, reason=str(exc)[:80])
        return

    queue: asyncio.Queue[dict] = asyncio.Queue()
    client_task = asyncio.create_task(_read_client(websocket, queue))
    upstream_task: asyncio.Task | None = None
    client_message_task: asyncio.Task | None = None
    closing = False
    try:
        async with connect(
            endpoint,
            additional_headers=headers,
            open_timeout=10,
            ping_interval=20,
            ping_timeout=20,
            max_size=4 * 1024 * 1024,
        ) as upstream:
            await upstream.send(json.dumps(update, ensure_ascii=False))
            upstream_task = asyncio.create_task(upstream.recv())
            client_message_task = asyncio.create_task(queue.get())
            provider_ready = False
            pending_audio = bytearray()
            pending_commit = False
            current_audio_bytes = 0
            generation = 0
            active_turn: _Turn | None = None
            response_active = False

            async def send_upstream(frame: dict) -> None:
                await upstream.send(json.dumps(frame, ensure_ascii=False))

            async def flush_pending() -> None:
                nonlocal pending_commit
                if pending_audio:
                    await send_upstream(
                        {
                            "type": "input_audio_buffer.append",
                            "audio": base64.b64encode(bytes(pending_audio)).decode("ascii"),
                        }
                    )
                    pending_audio.clear()
                if pending_commit:
                    await send_upstream({"type": "input_audio_buffer.commit"})
                    await send_upstream({"type": "response.create"})
                    pending_commit = False

            async def start_turn_if_needed() -> None:
                nonlocal generation, active_turn
                if active_turn is None:
                    generation += 1
                    active_turn = _Turn(generation, current_audio_bytes)
                    await _send(websocket, "turn_started", generation=generation)

            while True:
                waiters = {client_message_task}
                if upstream_task is not None:
                    waiters.add(upstream_task)
                done, _ = await asyncio.wait(waiters, return_when=asyncio.FIRST_COMPLETED)

                if client_message_task in done:
                    message = client_message_task.result()
                    if message.get("type") == "websocket.disconnect":
                        break
                    raw_bytes = message.get("bytes")
                    raw_text = message.get("text")
                    if raw_bytes is not None:
                        if not isinstance(raw_bytes, bytes) or len(raw_bytes) % 2:
                            await _send(websocket, "error", code="invalid_audio")
                        else:
                            current_audio_bytes += len(raw_bytes)
                            if provider_ready:
                                await send_upstream(
                                    {
                                        "type": "input_audio_buffer.append",
                                        "audio": base64.b64encode(raw_bytes).decode("ascii"),
                                    }
                                )
                            else:
                                pending_audio.extend(raw_bytes)
                    elif raw_text is not None:
                        try:
                            command = json.loads(raw_text)
                        except json.JSONDecodeError:
                            await _send(websocket, "error", code="invalid_command")
                            command = None
                        if isinstance(command, dict):
                            command_type = command.get("type")
                            if command_type == "speech_started":
                                if response_active:
                                    await send_upstream({"type": "response.cancel"})
                                    response_active = False
                                await send_upstream({"type": "input_audio_buffer.clear"}) if provider_ready else None
                                pending_audio.clear()
                                current_audio_bytes = 0
                                active_turn = None
                                generation += 1
                                await _send(websocket, "interrupted", generation=generation)
                                await _send(websocket, "listening", generation=generation)
                            elif command_type == "commit":
                                if current_audio_bytes < MIN_AUDIO_BYTES:
                                    await _send(websocket, "error", code="audio_too_short")
                                    current_audio_bytes = 0
                                    pending_audio.clear()
                                elif active_turn is not None:
                                    await _send(websocket, "error", code="turn_in_progress")
                                else:
                                    await start_turn_if_needed()
                                    if provider_ready:
                                        await send_upstream({"type": "input_audio_buffer.commit"})
                                        await send_upstream({"type": "response.create"})
                                    else:
                                        pending_commit = True
                            elif command_type == "cancel":
                                if provider_ready:
                                    await send_upstream({"type": "input_audio_buffer.clear"})
                                    if response_active:
                                        await send_upstream({"type": "response.cancel"})
                                pending_audio.clear()
                                pending_commit = False
                                current_audio_bytes = 0
                                response_active = False
                                active_turn = None
                                generation += 1
                                await _send(websocket, "cancelled", generation=generation)
                            elif command_type == "close":
                                break
                            else:
                                await _send(websocket, "error", code="unknown_command")
                    client_message_task = asyncio.create_task(queue.get())

                if upstream_task is not None and upstream_task in done:
                    try:
                        raw_provider = upstream_task.result()
                    except (ConnectionClosed, InvalidHandshake, InvalidStatus):
                        await _send(websocket, "error", code="provider_closed")
                        break
                    if not isinstance(raw_provider, str):
                        upstream_task = asyncio.create_task(upstream.recv())
                        continue
                    try:
                        provider_message = json.loads(raw_provider)
                    except json.JSONDecodeError:
                        await _send(websocket, "error", code="provider_protocol")
                        break
                    if not isinstance(provider_message, dict):
                        upstream_task = asyncio.create_task(upstream.recv())
                        continue

                    kind = provider_message.get("type")
                    if kind == "error":
                        await _send(websocket, "error", code=_provider_error_code(provider_message))
                        break
                    if kind == "session.updated":
                        provider_ready = True
                        await _send(
                            websocket,
                            "ready",
                            session_id=session_id,
                            audio_format="pcm16",
                            provider=provider,
                            model=model,
                        )
                        await flush_pending()
                    elif kind == "response.created":
                        response_active = True
                        await start_turn_if_needed()
                    elif kind == "conversation.item.input_audio_transcription.completed":
                        transcript = provider_message.get("transcript")
                        if active_turn is not None and isinstance(transcript, str):
                            active_turn.user_text = transcript.strip()
                            await _send(
                                websocket,
                                "transcription_final",
                                text=active_turn.user_text,
                                mock=False,
                                engine="qwen-realtime",
                                generation=active_turn.generation,
                            )
                    elif kind == "response.audio_transcript.delta":
                        delta = provider_message.get("delta")
                        if active_turn is not None and isinstance(delta, str):
                            active_turn.assistant_text_deltas.append(delta)
                    elif kind in {"response.audio_transcript.done", "response.text.done"}:
                        text = provider_message.get("transcript") or provider_message.get("text")
                        if active_turn is not None and isinstance(text, str):
                            active_turn.assistant_text = sanitize_for_speech(text.strip())
                            await _send(
                                websocket,
                                "reply_text",
                                text=active_turn.assistant_text,
                                mock=False,
                                generation=active_turn.generation,
                            )
                    elif kind == "response.audio.delta":
                        audio = _decode_provider_audio(provider_message.get("delta"))
                        if active_turn is not None and audio:
                            converted = active_turn.resampler.feed(audio)
                            if converted:
                                await _send(
                                    websocket,
                                    "reply_audio",
                                    audio_base64=base64.b64encode(converted).decode("ascii"),
                                    mime="audio/pcm",
                                    mock=False,
                                    generation=active_turn.generation,
                                )
                    elif kind == "response.done":
                        response_active = False
                        response = provider_message.get("response")
                        status = response.get("status") if isinstance(response, dict) else ""
                        if active_turn is not None:
                            tail = active_turn.resampler.flush()
                            if tail:
                                await _send(
                                    websocket,
                                    "reply_audio",
                                    audio_base64=base64.b64encode(tail).decode("ascii"),
                                    mime="audio/pcm",
                                    mock=False,
                                    generation=active_turn.generation,
                                )
                            if not active_turn.assistant_text:
                                active_turn.assistant_text = sanitize_for_speech(
                                    "".join(active_turn.assistant_text_deltas).strip()
                                    or _response_text(provider_message)
                                )
                                if active_turn.assistant_text:
                                    await _send(
                                        websocket,
                                        "reply_text",
                                        text=active_turn.assistant_text,
                                        mock=False,
                                        generation=active_turn.generation,
                                    )
                            if status == "completed":
                                await run_in_threadpool(
                                    sessions.commit_turn,
                                    session_id,
                                    active_turn.user_text,
                                    active_turn.assistant_text,
                                    mock_asr=False,
                                    asr_engine="qwen-realtime",
                                    mock_llm=False,
                                )
                                await _send(
                                    websocket,
                                    "turn_complete",
                                    generation=active_turn.generation,
                                )
                            elif status == "cancelled":
                                await _send(
                                    websocket,
                                    "turn_cancelled",
                                    generation=active_turn.generation,
                                )
                            else:
                                await _send(websocket, "error", code="provider_response_failed")
                            active_turn = None
                        current_audio_bytes = 0

                    upstream_task = asyncio.create_task(upstream.recv())
            closing = True
    except (ConnectionClosed, InvalidHandshake, InvalidStatus, OSError):
        if not closing:
            logger.exception("Qwen realtime connection failed for %s", session_id)
            try:
                await _send(websocket, "error", code="provider_unavailable")
            except Exception:
                pass
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.exception("Qwen realtime bridge failed for %s", session_id)
        try:
            await _send(websocket, "error", code="provider_error")
        except Exception:
            pass
    finally:
        if upstream_task is not None and not upstream_task.done():
            upstream_task.cancel()
        if client_message_task is not None and not client_message_task.done():
            client_message_task.cancel()
        if not client_task.done():
            client_task.cancel()
        for task in (upstream_task, client_message_task, client_task):
            if task is not None:
                try:
                    await task
                except (asyncio.CancelledError, ConnectionClosed, WebSocketDisconnect):
                    pass
