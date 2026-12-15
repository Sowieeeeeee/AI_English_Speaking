"""Beijing Omni Flash, non-realtime. Keep content in memory and speech synthesis local."""

import asyncio
import base64
import io
import json
import shutil
import time
import wave
from contextlib import asynccontextmanager, nullcontext
from pathlib import Path

import httpx

from .local_turn import chunks_until_end, wait_until
from .pilot import words_match
from .pilot_a import PilotModels, http_timing, safe_code
from .pilot_budget import Ledger, OMNI_MAX_OUTPUT, compare_active
from .pilot_manual import elapsed
from .pilot_samples import MS, PROMPT

MODEL = "qwen3.8-omni-flash"
TRANSCRIBE = "Transcribe the English speech exactly. Return only the words spoken, without commentary."


def payload(pcm, *, coach):
    if not 0 < len(pcm) <= 12000 * MS or len(pcm) % 2:
        raise ValueError("unexpected input duration")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", ""))
        wav.writeframes(pcm)
    encoded = base64.b64encode(buf.getvalue()).decode("ascii")
    request = {
        "model": MODEL, "modalities": ["text"], "enable_thinking": False,
        "max_tokens": OMNI_MAX_OUTPUT, "stream": coach,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": PROMPT if coach else TRANSCRIBE},
            {"type": "input_audio", "input_audio": {"data": "data:audio/wav;base64," + encoded, "format": "wav"}},
        ]}],
    }
    if coach:
        request["stream_options"] = {"include_usage": True}
    return request


async def packets(response, streaming):
    if not streaming:
        yield json.loads(await response.aread())
        return
    async for line in response.aiter_lines():
        if not line or line.startswith(":"):
            continue
        if not line.startswith("data:"):
            raise ValueError("malformed stream")
        data = line[5:].strip()
        if data == "[DONE]":
            return
        yield json.loads(data)
    raise ValueError("incomplete stream")


async def read_reply(response, report, end):
    report["http_status"] = response.status_code
    if response.status_code != 200:
        report["status"] = "rejected"
        try:
            report["provider_code"] = safe_code(json.loads(await response.aread()))
        except ValueError:
            report["provider_code"] = "unclassified"
        raise ValueError("request rejected")
    media = response.headers.get("content-type", "").partition(";")[0].strip().lower()
    if media not in {"text/event-stream", "application/json"}:
        raise ValueError("unexpected content type")
    streaming = report["stream_received"] = media == "text/event-stream"
    chunks = []
    finished = False
    async for packet in packets(response, streaming):
        if "error" in packet:
            report["provider_code"] = safe_code(packet)
            raise ValueError("model error")
        if packet.get("model") != MODEL:
            raise ValueError("unexpected model")
        report["model_confirmed"] = True
        usage = packet.get("usage")
        if usage:
            inputs, outputs = usage.get("prompt_tokens"), usage.get("completion_tokens")
            Ledger.validate_usage("D", inputs, outputs)
            report["usage"] = {"input_tokens": inputs, "output_tokens": outputs}
            details = usage.get("prompt_tokens_details") or {}
            for key in ("cached_tokens", "audio_tokens"):
                count = details.get(key)
                if type(count) is int and 0 <= count <= inputs:
                    report["usage"]["input_" + key] = count
        choices = packet["choices"]
        if not choices:
            continue
        if finished or len(choices) != 1 or choices[0]["index"] != 0:
            raise ValueError("unexpected extra reply")
        choice = choices[0]
        part = choice["delta" if streaming else "message"]
        if part.get("tool_calls") or part.get("audio") or part.get("reasoning_content"):
            raise ValueError("unexpected output modality")
        text = part.get("content")
        if text:
            report.setdefault("first_text_ms", elapsed(end))
            chunks.append(text)
        finished = choice.get("finish_reason") == "stop"
    answer = "".join(chunks).strip()
    if not finished or not answer or "usage" not in report:
        raise ValueError("incomplete reply or missing usage")
    report.update(text_done_ms=elapsed(end), text_chunks=len(chunks), responses=1)
    return answer


@asynccontextmanager
async def local_voice():
    """Start the offline Windows voice before input. Pass data only via stdin."""
    proc = await asyncio.create_subprocess_exec(
        shutil.which("pwsh.exe"), "-NoProfile", "-NonInteractive", "-File",
        str(Path(__file__).with_name("synthesize.ps1")), "-Reply",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        if (await proc.stdout.readline()).strip() != b"READY":
            raise ValueError("local voice unavailable")
        yield proc
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


async def speak(proc, text, player, report, origin):
    if len(text.encode("utf8")) > 400:
        raise ValueError("reply too long")
    started = time.perf_counter()
    raw, _ = await proc.communicate(json.dumps([text]).encode("ascii"))
    if proc.returncode:
        raise ValueError("offline synthesis failed")
    pcm = base64.b64decode(raw.strip(), validate=True)
    report["synth_ms"] = elapsed(started)
    player.feed(pcm)
    player.finished = True
    report["output_ms"] = round(len(pcm) / 48, 2)
    while player.first_voice is None:
        if player.position >= len(pcm) and time.perf_counter() >= player.last_output:
            raise ValueError("no audible output")
        await asyncio.sleep(0.005)
    report["play_ms"] = round((player.first_voice - origin) * 1000, 2)
    report["first_voice_ms"] = round(report["play_ms"] - report["end_ms"], 2)
    if report["first_voice_ms"] >= 10000:
        raise TimeoutError


async def measure_omni(case, values, player, report):
    coach = report["mode"] == "coach"
    report.update(model=MODEL, stream_requested=coach, phase="prepare")
    models = PilotModels(values["G1_DASHSCOPE_API_KEY"], values["G1_DASHSCOPE_WORKSPACE_ID"], 0)
    async with (local_voice() if coach else nullcontext()) as voice:
        pcm = bytearray()
        origin = time.perf_counter()
        for chunk in chunks_until_end(case.pcm):
            await wait_until(origin + (len(pcm) + len(chunk)) / MS / 1000)
            pcm.extend(chunk)
        report.update(commit_ms=elapsed(origin), input_ms=len(pcm) // MS)
        if report["input_ms"] < case.end_ms:
            report["status"] = "premature_commit"
            return
        end = origin + case.end_ms / 1000
        report["phase"] = "request"
        async with asyncio.timeout(max(0, end + 10 - time.perf_counter())):
            request = payload(pcm, coach=coach)
            async with httpx.AsyncClient(verify=models.tls, trust_env=False, follow_redirects=False,
                                         timeout=None) as client:
                if not compare_active():
                    raise TimeoutError
                report["dispatch_ms"] = elapsed(end)
                async with client.stream("POST", models.chat, headers=models.headers, json=request,
                                         extensions={"trace": http_timing(report)}) as response:
                    report["phase"] = "read_reply"
                    answer = await read_reply(response, report, end)
            if coach:
                report["phase"] = "local_voice"
                report["one_question"] = answer.endswith("?") and answer.count("?") == 1
                await speak(voice, answer, player, report, origin)
            else:
                report["words_match"] = words_match(case, answer)
    if coach:
        await player.drain()
    report.update(phase="done", status="ok")
