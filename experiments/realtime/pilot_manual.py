"""One approved manual turn, with a fresh connection and no retries."""

import asyncio
import json
import time

from websockets.exceptions import ConnectionClosed, InvalidStatus

from .higgs import HiggsSession
from .local_turn import chunks_until_end, classify, observe_interruption, wait_until
from .pilot_a import DirectSocket, safe_code
from .pilot_budget import COMPARE, MANUAL, Ledger, active, compare_active
from .pilot_player import StreamPlayer
from .pilot_samples import MS, PROMPT, verified_samples
from .qwen import QwenSession

MODELS = {"B": "higgs-realtime-1.5", "C": "qwen3.8-omni-flash-realtime"}


def elapsed(start):
    return round((time.perf_counter() - start) * 1000, 2)


def validate_session(route, config, report, *, semantic=False):
    """Check only negotiated protocol fields. Never serialize the acknowledgement."""
    report["phase"] = "verify_format"
    audio = config["audio"]
    source, target = audio["input"], audio["output"]
    if route == "B":
        turn = source.get("turn_detection")
        transcript = source.get("transcription")
        fmt, rate = "audio/pcm", "rate"
        cap = config.get("max_output_tokens")
        if cap != 512:
            report["phase"] = "verify_output_limit"
            raise ValueError("unexpected output cap")
    else:
        turn = config.get("turn_detection")
        transcript = config.get("input_audio_transcription")
        fmt, rate = "pcm", "sample_rate"
        cap = config.get("max_tokens")
        if cap != 256:
            report["phase"] = "verify_output_limit"
            raise ValueError("unexpected output cap")
    # An empty transcription object with no model does not request a separate STT service.
    report["vad_disabled"] = turn is None
    report["transcription_disabled"] = transcript is None or (
        isinstance(transcript, dict) and not any(transcript.values()))
    report["tools_disabled"] = not config.get("tools")
    correct_mode = (isinstance(turn, dict) and turn.get("type") == "semantic_vad") if semantic else turn is None
    if not (correct_mode and report["transcription_disabled"] and report["tools_disabled"]):
        report["phase"] = "verify_semantic_mode" if semantic else "verify_manual_mode"
        raise ValueError("unexpected automation")
    for obj, hz in ((source, 16000), (target, 24000)):
        if obj["format"]["type"] != fmt or obj["format"][rate] != hz:
            raise ValueError("unexpected audio format")
    if config.get("model") != MODELS[route]:
        report["phase"] = "verify_model"
        raise ValueError("unexpected model")
    report["model_confirmed"] = config.get("model") == MODELS[route]
    report["cap_echoed"] = cap is not None
    report["semantic_ack" if semantic else "manual_ack"] = True


def measured_usage(response):
    usage = response.get("usage") or {}
    result = {}
    for side in ("input", "output"):
        key = side + "_tokens"
        value = usage.get(key)
        if type(value) is int and value >= 0:
            result[key] = value
        detail = usage.get(key + "_details") or usage.get(side + "_token_details") or {}
        for field in ("text_tokens", "audio_tokens", "cached_tokens"):
            value = detail.get(field)
            if type(value) is int and value >= 0:
                result[side + "_" + field] = value
    return result


async def manual_turn(ws, session, outbox, case, player, report, *, local=False):
    epoch = session.connect()
    origin = None

    async def flush():
        while outbox:
            frame = outbox.pop(0)
            if frame["type"] == "session.update":
                config = frame["session"]
                config["instructions"] = PROMPT
                if session.route == "B":
                    config.update(reasoning={"effort": "off"}, truncation="disabled")
                    config["audio"]["input"]["transcription"] = None
                else:
                    config["max_tokens"] = 256
            elif frame["type"] == "response.cancel":
                report["cancel_sent"] = True
            elif frame["type"] == "conversation.item.truncate":
                report["truncate_ms"] = frame["audio_end_ms"]
            await ws.send(json.dumps(frame))

    async def receive():
        message = json.loads(await ws.recv())
        kind = message.get("type")
        if kind in {"session.created", "session.updated", "error", "input_audio_buffer.committed",
                    "response.created", "response.done", session.audio_event}:
            report["last_event"] = kind
        if kind == "error":
            report["provider_code"] = safe_code(message)
        if kind in {"input_audio_buffer.speech_started", "input_audio_buffer.speech_stopped"}:
            raise ValueError("automatic turn detected")
        if kind == "response.created" and not report.get("requested"):
            raise ValueError("unsolicited reply")
        at_ms = elapsed(origin) if origin is not None else 0
        event = session.receive(epoch, message, at_ms)
        report["responses"] = len(session.responses)
        if len(session.responses) > 1:
            raise ValueError("unexpected second response")
        if kind == "response.done":
            report["usage"] = measured_usage(message["response"])
        if session.state == "closed" or event in {"cancelled", "no_audio", "error"}:
            report["status"] = event or "protocol"
            raise ValueError("model stage failed")
        return event, message

    report["phase"] = "session"
    await flush()
    while session.state != "ready":
        event, message = await receive()
        if event == "ready":
            report["phase"] = "verify_session"
            validate_session(session.route, message["session"], report)
        await flush()

    report["phase"] = "audio_input"
    if not 0 < case.end_ms <= 12000:
        raise ValueError("invalid duration")
    origin = time.perf_counter()
    report["input_ms"] = 0
    if local:
        chunks = chunks_until_end(case.pcm)
    else:
        audio = case.pcm[:case.end_ms * MS]
        chunks = (audio[offset:offset + 100 * MS] for offset in range(0, len(audio), 100 * MS))
    for chunk in chunks:
        report["input_ms"] += len(chunk) // MS
        await wait_until(origin + report["input_ms"] / 1000)
        session.append(chunk)
        await flush()

    report["phase"] = "commit"
    report["commit_ms"] = elapsed(origin)
    session.commit()
    commit, create = outbox
    outbox.clear()
    await ws.send(json.dumps(commit))
    deadline = origin + case.end_ms / 1000 + 10
    async with asyncio.timeout(max(0, deadline - time.perf_counter())):
        while True:
            _, message = await receive()
            if message["type"] == "input_audio_buffer.committed":
                break
        report["commit_ack_ms"] = elapsed(origin)
        report["phase"] = "response"
        report["requested"] = True
        await ws.send(json.dumps(create))

    try:
        if local and case.intervention:
            try:
                async with asyncio.TaskGroup() as tasks:
                    tasks.create_task(observe_interruption(case, player, session, flush, report))
                    await receive_audio(receive, session, player, report, origin, deadline)
            except ExceptionGroup as errors:
                raise errors.exceptions[0]
        else:
            await receive_audio(receive, session, player, report, origin, deadline)
    finally:
        if report.get("mode") == "bounded" and "rx_ms" in report and "done_ms" not in report:
            # An interrupted stream can have audible data but cannot count as a completed reply.
            report["partial_output_ms"] = round(len(player.audio) / 48, 2)
            report["partial_starved_ms"] = round(player.starved / 24, 2)
            report["buffer_release"] = player.buffer_release
            if player.first_write is not None:
                report["partial_startup_wait_ms"] = round((player.first_write - origin) * 1000 - report["rx_ms"], 2)
            if player.first_voice is not None:
                report["partial_first_voice_ms"] = round((player.first_voice - origin) * 1000 - case.end_ms, 2)
    return origin


async def receive_audio(receive, session, player, report, origin, deadline):
    while True:
        # Check the first-voice deadline even when no more events arrive.
        if player.first_voice is None:
            try:
                async with asyncio.timeout(max(0, deadline - time.perf_counter())):
                    event, message = await receive()
            except TimeoutError:
                if player.first_voice is None or player.first_voice >= deadline:
                    raise
                continue
        else:
            if player.first_voice >= deadline:
                raise TimeoutError
            event, message = await receive()
        if event == "started":
            report["response_ms"] = elapsed(origin)
        elif event == "audio":
            playback = session.playback
            if len(playback.audio) > 576000:
                report["status"] = "audio_limit"
                raise ValueError("output exceeds 12 seconds")
            report.setdefault("rx_ms", playback.rx_ms)
            player.feed(playback.audio[len(player.audio):])
            if report.get("mode") == "bounded":
                report["audio_chunks"] = report.get("audio_chunks", 0) + 1
                report["last_audio_ms"] = elapsed(origin)
            report["phase"] = "audio_output"
        elif event == "completed" or ("halt_ms" in report and message["type"] == "response.done"):
            if message["response"]["status"] not in {"completed", "cancelled"}:
                raise ValueError("unexpected response status")
            report["response_status"] = message["response"]["status"]
            report["done_ms"] = elapsed(origin)
            player.finished = True
            report["phase"] = "playback"
            return


async def measure(route, case, values, player, report, *, local=False):
    outbox = []
    if route == "B":
        session = HiggsSession(outbox.append, manual=True)
        key = values["G1_BOSON_API_KEY"]
        endpoint = session.endpoint
    else:
        session = QwenSession(outbox.append, manual=True)
        key = values["G1_DASHSCOPE_API_KEY"]
        endpoint = session.endpoint(values["G1_DASHSCOPE_WORKSPACE_ID"])
    window = compare_active if report.get("approval") == COMPARE else active
    if not window():
        raise TimeoutError
    report["phase"] = "connect"
    start = time.perf_counter()
    try:
        async with asyncio.timeout(29):
            async with DirectSocket(endpoint, proxy=None, additional_headers={"Authorization": "Bearer " + key},
                                    open_timeout=10, close_timeout=0.25, max_size=1048576, max_queue=4) as ws:
                report["open_ms"] = elapsed(start)
                origin = await manual_turn(ws, session, outbox, case, player, report, local=local)
    except InvalidStatus as exc:
        report["http_status"] = exc.response.status_code
        report["status"] = "rejected"
        return
    except ConnectionClosed as exc:
        code = exc.rcvd.code if exc.rcvd else 1006
        report["close_code"] = code
        report["status"] = session.close_codes.get(code, "disconnected")
        return
    finally:
        report["connection_ms"] = elapsed(start)
    report["ready_ms"] = round((origin - start) * 1000, 2)
    if "halt_ms" not in report:
        await player.drain()
    if local:
        report.update(player.gain_times)
    report["output_ms"] = round(len(player.audio) / 48, 2)
    report["starved_ms"] = round(player.starved / 24, 2)
    report["underflows"] = player.underflows
    if player.first_voice is None:
        report["status"] = "no_audio"
        return
    report["write_ms"] = round((player.first_write - origin) * 1000, 2)
    if report.get("mode") == "bounded":
        report["startup_wait_ms"] = round(report["write_ms"] - report["rx_ms"], 2)
        report["buffer_release"] = player.buffer_release
    report["play_ms"] = round((player.first_voice - origin) * 1000, 2)
    report["first_voice_ms"] = round(report["play_ms"] - case.end_ms, 2)
    report["status"] = classify(case, report) if local else "ok"
    if report["first_voice_ms"] >= 10000 or (not local and report["first_voice_ms"] < 0):
        report["status"] = "timeout"
    report["phase"] = "done"


def run_manual(route, number, values, ledger: Ledger, *, live, blockers):
    if route not in MODELS or type(number) is not int or not 1 <= number <= 10 or live not in (None, MANUAL):
        raise ValueError("invalid pilot request")
    result = {"route": route, "sample": number, "mode": "manual", "approval": MANUAL,
              "attempts": 0, "blockers": list(blockers), "model": MODELS[route]}
    if not active():
        result["blockers"] = ["outside_approval_window"]
        return result
    result["attempts_used"] = ledger.attempts_used(route)
    result["next_sample"] = ledger.next_manual(route)
    if result["next_sample"] is None:
        limit = 10 if route == "B" else 1
        result["blockers"].append(
            "attempt_limit_reached" if result["attempts_used"] >= limit else "manual_usage_pending"
        )
    elif live and result["next_sample"] != number:
        result["blockers"].append("sample_out_of_order")
    if not live or result["blockers"]:
        return result

    case = verified_samples()[number - 1]
    with ledger.dispatch_lock(), StreamPlayer() as player:
        ledger.reserve(route, number, approval=MANUAL)
        result["attempts"] = 1
        try:
            asyncio.run(measure(route, case, values, player, result))
            if result.get("status") == "ok":
                usage = result["usage"]
                try:
                    ledger.check_usage(route, number, usage.get("input_tokens"), usage.get("output_tokens"))
                    result["usage_checked"] = True
                except ValueError:
                    result["usage_checked"] = False
        except TimeoutError:
            result["status"] = "timeout"
        except OSError:
            result["status"] = "transport_error"
        except Exception:
            result.setdefault("status", "protocol")
        result["next_sample"] = ledger.next_manual(route)
        result["attempts_used"] = ledger.attempts_used(route)
        _, currency, holds = ledger.pending(route)
        result["outstanding"] = {"currency": currency, "held_micros": holds}
    return result
