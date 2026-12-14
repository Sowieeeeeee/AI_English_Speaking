"""Single-attempt Beijing model calls for the A pilot. No live application settings."""

import asyncio
import io
import json
import socket
import ssl
import struct
import time
import uuid
import wave
from contextlib import asynccontextmanager, contextmanager, nullcontext

import httpx
from websockets.asyncio.client import connect

from backend.app.services.asr import qwen_asr_payload, qwen_asr_text, valid_qwen_key
from backend.app.services.dialogue_models import Reply, Speech, Transcription
from backend.app.services.voice_http import voice_tls
from .pilot_budget import active
from .pilot_samples import PROMPT
from .qwen import QwenSession

ASR = "qwen3-asr-flash"
LLM = "qwen-plus-2025-12-01"
TTS = "cosyvoice-v3-flash"

# Only reviewed protocol constants can leave the process. Raw error text can
# contain input audio, user text, workspace IDs and authentication details.
SAFE_CODES = {
    "InvalidParameter", "InvalidParameter.DataInspection", "invalid_parameter",
    "invalid_request_error", "InvalidApiKey", "invalid_api_key", "AccessDenied",
    "access_denied", "Arrearage", "InvalidWorkspace", "WorkspaceNotFound",
    "NotAuthorized", "NOT AUTHORIZED", "ModelNotFound", "model_not_found",
    "InvalidRequest", "UnsupportedOperation", "InvalidInput", "DataInspectionFailed",
    "Throttling.RateQuota", "Throttling.AllocationQuota", "insufficient_quota",
    "InternalError", "ServiceUnavailable", "InternalError.Algo.InvalidParameter",
}


def safe_code(body):
    if isinstance(body, dict):
        error = body.get("error")
        for record in (body, error):
            if not isinstance(record, dict):
                continue
            for field in ("code", "error_code", "type"):
                value = record.get(field)
                if isinstance(value, str) and value in SAFE_CODES:
                    return value
    return "unclassified"


def http_timing(stats, *, clock=time.perf_counter):
    fields = {
        "connection.connect_tcp": "connect_ms",
        "connection.start_tls": "tls_ms",
        "http11.send_request_body": "upload_ms",
        "http11.receive_response_headers": "wait_headers_ms",
    }
    starts = {}

    async def trace(event, info):
        # Never retain info, which includes credentials, headers and endpoint.
        phase, _, action = event.rpartition(".")
        if phase not in fields:
            return
        if action == "started":
            starts[phase] = clock()
        elif action in {"complete", "failed"} and phase in starts:
            stats[fields[phase]] = round((clock() - starts.pop(phase)) * 1000, 2)
            if action == "failed":
                stats["failed_phase"] = fields[phase].removesuffix("_ms")

    return trace


def _audible_offset(pcm, start=0):
    for offset in range(start, len(pcm) - 479, 480):
        frame = struct.unpack_from("<240h", pcm, offset)
        if sum(x * x for x in frame) > 240 * (32768 * 0.016) ** 2:
            return offset // 48
    return None


def leading_silence_ms(pcm):
    """10 ms windows on mono 24 kHz PCM16, using the input VAD's RMS threshold."""
    offset = _audible_offset(pcm)
    if offset is None:
        raise ValueError("no audible output")
    return offset


class DirectSocket(connect):
    # Never forward the bearer header to another endpoint.
    def process_redirect(self, exc):
        return exc


class PilotModels:
    def __init__(self, key, workspace, deadline):
        if not valid_qwen_key(key):
            raise ValueError("missing or invalid pilot credential")
        if workspace:
            QwenSession.endpoint(workspace)
        host = f"{workspace}.cn-beijing.maas.aliyuncs.com" if workspace else "dashscope.aliyuncs.com"
        self.chat = f"https://{host}/compatible-mode/v1/chat/completions"
        self.tts = f"wss://{host}/api-ws/v1/inference"
        self.headers = {"Authorization": "Bearer " + key}
        self.deadline = deadline
        self.calls = []
        self.usage = {}
        self.stages = {}
        started = time.perf_counter()
        self.tls = voice_tls(trust_env=False)
        self.tls_setup_ms = round((time.perf_counter() - started) * 1000, 2)
        self._client = None

    def _new_client(self):
        return httpx.AsyncClient(verify=self.tls, trust_env=False, follow_redirects=False, timeout=None)

    @asynccontextmanager
    async def turn(self):
        # Only the two serial calls to the same Beijing endpoint share a connection.
        async with self._new_client() as client:
            self._client = client
            try:
                yield
            finally:
                self._client = None

    @contextmanager
    def _observe(self, model):
        started = time.perf_counter()
        stats = self.stages[model] = {"status": "pending"}
        try:
            yield stats
            stats["status"] = "ok"
        except asyncio.CancelledError:
            stats["status"] = "cancelled"
            raise
        except Exception as exc:
            if stats["status"] == "pending":
                if isinstance(exc, (TimeoutError, httpx.TimeoutException)):
                    stats["status"] = "timeout"
                elif isinstance(exc, (OSError, httpx.TransportError)):
                    stats["status"] = "transport_error"
                    cause = exc
                    for _ in range(6):
                        if isinstance(cause, socket.gaierror):
                            stats["status"] = "dns_error"
                            break
                        if isinstance(cause, ssl.SSLError):
                            stats["status"] = "tls_error"
                            break
                        cause = cause.__cause__ or cause.__context__
                        if cause is None:
                            break
                else:
                    stats["status"] = "protocol_error"
            raise
        finally:
            stats["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 2)

    def _start(self, model):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0 or not active():
            raise TimeoutError
        if self.calls != {ASR: [], LLM: [ASR], TTS: [ASR, LLM]}[model]:
            raise RuntimeError("unexpected model call")
        self.calls.append(model)
        return remaining

    async def _post(self, model, payload):
        with self._observe(model) as stats:
            async with asyncio.timeout(self._start(model)):
                return await self._chat(model, payload, stats)

    async def _chat(self, model, payload, stats):
        async with (nullcontext(self._client) if self._client else self._new_client()) as client:
            response = await client.post(self.chat, json={"model": model, **payload}, headers=self.headers,
                                         extensions={"trace": http_timing(stats)})
            client.cookies.clear()
            stats["http_status"] = response.status_code
            if response.status_code != 200:
                stats["status"] = "refused"
                try:
                    stats["provider_code"] = safe_code(response.json())
                except ValueError:
                    stats["provider_code"] = "unclassified"
                raise ValueError("model refused the request")
            data = response.json()
            if data.get("model") != model:
                stats["status"] = "model_mismatch"
                raise ValueError("unexpected model version")
            fields = ("prompt_tokens", "completion_tokens")
            if model == ASR:
                fields += ("seconds",)
            for name in fields:
                value = data.get("usage", {}).get(name)
                if type(value) is int and value >= 0:
                    self.usage[model + "." + name] = value
            if model == ASR:
                return qwen_asr_text(data)
            text = data["choices"][0]["message"]["content"].strip()
            if not text:
                raise ValueError("empty text")
            return text

    async def transcribe(self, audio, mime, *, scenario_id):
        with wave.open(io.BytesIO(audio), "rb") as wav:
            if wav.getparams()[:3] != (1, 2, 16000) or not 0 < wav.getnframes() <= 192000:
                raise ValueError("unexpected input format")
            self.usage["asr_samples"] = wav.getnframes()
        text = await self._post(ASR, qwen_asr_payload(audio, "audio/wav"))
        return Transcription(text, False, ASR)

    async def reply(self, scenario_id, history, **_):
        text = history[-1]["text"]
        # Leave margin for chat formatting even in the one-byte-per-token case.
        if len((text + PROMPT).encode("utf8")) > 3500:
            raise ValueError("input over pilot limit")
        answer = await self._post(LLM, {
            "messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": text}],
            "max_tokens": 100, "enable_thinking": False, "stream": False,
        })
        if not (0 < self.usage[LLM + ".prompt_tokens"] <= 4000
                and 0 < self.usage[LLM + ".completion_tokens"] <= 100):
            raise ValueError("unexpected dialogue usage")
        return Reply(answer, False)

    async def synthesize(self, text):
        if self._client is not None:
            await self._client.aclose()
        with self._observe(TTS) as stats:
            return await self._speak(text, stats)

    async def _speak(self, text, stats):
        if not 0 < len(text.encode("utf8")) <= 400:
            stats["status"] = "text_limit"
            raise ValueError("TTS text outside English pilot bounds")
        self.usage["tts_input_chars"] = len(text)
        task_id = uuid.uuid4().hex

        def frame(action, payload):
            return json.dumps({"header": {"action": action, "task_id": task_id, "streaming": "duplex"},
                               "payload": payload})

        pcm = bytearray()
        started = False
        opened = time.perf_counter()
        async with asyncio.timeout(self._start(TTS)):
            async with DirectSocket(self.tts, additional_headers=self.headers, proxy=None,
                                    close_timeout=0.2, max_size=576000, max_queue=1) as ws:
                stats["ws_open_ms"] = round((time.perf_counter() - opened) * 1000, 2)
                await ws.send(frame("run-task", {
                    "task_group": "audio", "task": "tts", "function": "SpeechSynthesizer",
                    "model": TTS, "input": {}, "parameters": {
                        "text_type": "PlainText", "voice": "longanyang", "format": "pcm",
                        "sample_rate": 24000, "enable_ssml": False,
                    },
                }))
                while True:
                    raw = await ws.recv()
                    if isinstance(raw, bytes):
                        if not started or len(pcm) + len(raw) > 576000:
                            raise ValueError("unexpected TTS audio")
                        elapsed = round((time.perf_counter() - opened) * 1000, 2)
                        if raw and not pcm:
                            stats["first_chunk_ms"] = elapsed
                        scan_from = len(pcm) // 480 * 480
                        pcm.extend(raw)
                        stats["received_samples"] = len(pcm) // 2
                        if "first_voiced_ms" not in stats and _audible_offset(pcm, scan_from) is not None:
                            stats["first_voiced_ms"] = elapsed
                        continue
                    packet = json.loads(raw)
                    header = packet["header"]
                    if header.get("task_id") != task_id:
                        raise ValueError("unmatched TTS event")
                    event = header["event"]
                    if event == "task-started" and not started:
                        started = True
                        stats["task_ready_ms"] = round((time.perf_counter() - opened) * 1000, 2)
                        await ws.send(frame("continue-task", {"input": {"text": text}}))
                        await ws.send(frame("finish-task", {"input": {}}))
                    elif event == "task-finished" and started:
                        usage = packet.get("payload", {}).get("usage") or {}
                        chars = usage.get("characters") if isinstance(usage, dict) else None
                        if type(chars) is int and chars >= 0:
                            self.usage["tts_reported_chars"] = chars
                        break
                    elif event == "task-failed":
                        stats["status"] = "refused"
                        stats["provider_code"] = safe_code(header)
                        raise ValueError("TTS rejected task")
                    elif event != "result-generated":
                        raise ValueError("TTS protocol error")
        if not pcm or len(pcm) % 2 or not any(pcm):
            raise ValueError("missing TTS audio")
        self.usage["tts_output_samples"] = len(pcm) // 2
        return Speech(bytes(pcm), False, "audio/pcm")
