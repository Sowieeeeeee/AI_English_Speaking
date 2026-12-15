"""G1 preflight by default. Submit at most one approved case."""

import argparse
import base64
import io
import json
import logging
import os
import re
import tempfile
import time
import wave
from pathlib import Path

from dotenv import dotenv_values

from backend.app.services.asr import valid_qwen_key

from .measure import Trial
from .pilot_budget import APPROVAL, COMPARE, FIRST_RETRY, FULL_HOLD, MANUAL, REPEAT, ROOT, Ledger, active, compare_active
from .pilot_observation import interrupt, resume, send_frames
from .pilot_samples import PHRASES, baseline_commit_ms, verified_samples
from .qwen import QwenSession


def settings():
    env = ROOT / ".env"
    local = dotenv_values(env, interpolate=False) if env.is_file() else {}

    def read(name):
        return (os.environ.get(name) or local.get(name) or "").strip()

    key = read("G1_DASHSCOPE_API_KEY")
    if key == "${ASR_API_KEY}":
        key = read("ASR_API_KEY")
    return {
        "G1_DASHSCOPE_API_KEY": key,
        "G1_DASHSCOPE_WORKSPACE_ID": read("G1_DASHSCOPE_WORKSPACE_ID"),
        "G1_BOSON_API_KEY": read("G1_BOSON_API_KEY") or read("BosonAI_API_KEY"),
    }


def preflight(values, *, rates_verified=False, manual=False, approval=None):
    window = compare_active if approval == COMPARE else active
    if not window():
        return {route: ["outside_approval_window"] for route in "ABC"}
    blockers = {
        "A": [],
        "B": [] if manual else ["processing_region_unconfirmed", "cost_ceiling_unverified"],
        "C": [] if manual else ["single_response_ceiling_unverified"],
    }
    if not values.get("G1_DASHSCOPE_API_KEY"):
        for route in "AC":
            blockers[route].append("missing_beijing_test_key")
    elif not valid_qwen_key(values["G1_DASHSCOPE_API_KEY"]):
        for route in "AC":
            blockers[route].append("invalid_beijing_test_key")
    if not rates_verified:
        for route in "AC":
            blockers[route].append("account_rate_unverified")
    workspace = values.get("G1_DASHSCOPE_WORKSPACE_ID")
    if not workspace:
        blockers["C"].append("missing_workspace")
    else:
        try:
            QwenSession.endpoint(workspace)
        except ValueError:
            for route in "AC":
                blockers[route].append("invalid_workspace")
    if not values.get("G1_BOSON_API_KEY"):
        blockers["B"].append("missing_test_key")
    elif manual and not re.fullmatch(r"[A-Za-z0-9_.-]+", values["G1_BOSON_API_KEY"]):
        blockers["B"].append("invalid_test_key")
    return blockers


def play(pcm, on_start=None):
    import winsound

    stream = io.BytesIO()
    with wave.open(stream, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(24000)
        audio.writeframes(pcm)
    wave_bytes = stream.getvalue()
    started = time.monotonic()
    if on_start:
        on_start(started)
    winsound.PlaySound(wave_bytes, winsound.SND_MEMORY | winsound.SND_NODEFAULT)
    return started


def stop_playback():
    import winsound

    winsound.PlaySound(None, 0)


def words_match(case, text):
    phrases = PHRASES[case.number - 1]
    expected = " ".join(phrases) if case.kind == "pause" else phrases[0]
    return re.findall(r"\w+", expected.casefold()) == re.findall(r"\w+", text.casefold())


def first_turn(case, models, player):
    """Run the Web socket handler in-process with a disposable, isolated session."""
    from fastapi import FastAPI, WebSocket
    from fastapi.testclient import TestClient

    from backend.app.api.realtime import serve_dialogue
    from backend.app.core.session_store import SessionStore
    from backend.app.services.dialogue_turn import DialogueTurnService

    commit = baseline_commit_ms(case)
    early = case.number == 7 and case.kind == "pause" and commit == case.gap_start_ms + 700
    if case.number not in range(1, 10) or not early and commit != case.end_ms + 700:
        raise ValueError("unexpected commit point")
    with tempfile.TemporaryDirectory(prefix="g1-anonymous-") as scratch:
        store = SessionStore(Path(scratch))
        record = store.create("interview", "realtime", opening_reply="")
        turns = DialogueTurnService(store, models)
        app = FastAPI()

        @app.websocket("/turn")
        async def observe(socket: WebSocket):
            async with models.turn():
                await serve_dialogue(socket, record.session_id, store, turns)

        opened = time.monotonic()
        with TestClient(app) as client, client.websocket_connect("/turn?benchmark=1") as ws:
            if ws.receive_json()["event"] != "ready":
                raise ValueError("local WebSocket unavailable")
            origin = time.monotonic()
            send_frames(ws, case.pcm, origin, end_ms=commit + 20)
            sent = time.monotonic()
            models.deadline = min(opened + 29, origin + case.end_ms / 1000 + 10)
            ws.send_json({"type": "commit"})
            if ws.receive_json().get("event") != "turn_started":
                raise ValueError("turn failed to start")
            if early:
                return resume(ws, case, commit, origin, sent)
            for expected in ("transcription_final", "reply_text", "reply_audio"):
                event = ws.receive_json()
                if event.get("event") != expected or event.get("mock"):
                    raise ValueError("pilot stage failed")
                if expected == "transcription_final":
                    models.stages[event["engine"]]["words_match"] = words_match(case, event["text"])
            received = time.monotonic()
            pcm = base64.b64decode(event["audio_base64"], validate=True)
            if not pcm or event["mime"] != "audio/pcm" or len(pcm) > 576000:
                raise ValueError("missing or oversized audio")
            if time.monotonic() >= models.deadline:
                raise TimeoutError
            from .pilot_a import leading_silence_ms

            silence = leading_silence_ms(pcm)
            if time.monotonic() + silence / 1000 >= models.deadline:
                raise TimeoutError
            observation = {}
            status = "ok"
            if case.kind == "interrupt":
                if ws.receive_json().get("event") != "turn_complete":
                    raise ValueError("incomplete reply")
                observation = interrupt(ws, case, pcm, player, stop_playback, origin, silence)
                player_ms = observation["player_start_ms"]
                if "stopped_ms" not in observation:
                    status = "error"
            else:
                player_ms = (player(pcm) - origin) * 1000
            if origin + (player_ms + silence) / 1000 >= models.deadline:
                status = "timeout"
            row = Trial(
                route="A", source="player_estimate", sample=case.number, kind=case.kind, status=status,
                premature=False if case.kind == "pause" else None,
                end_ms=case.end_ms, commit_ms=(sent - origin) * 1000,
                rx_ms=(received - origin) * 1000, play_ms=player_ms + silence,
                interrupt_ms=observation.pop("interrupt_ms", None), stopped_ms=observation.pop("stopped_ms", None),
                **event["timings_ms"],
            )
            return {"trial": row.model_dump(exclude_none=True), "leading_silence_ms": silence,
                    "player_start_ms": player_ms, **observation,
                    "local_open_ms": (origin - opened) * 1000, "usage": models.usage}


def _show_pending(ledger, result, route):
    pending = ledger.pending(route)
    if pending:
        number, currency, held = pending
        result.setdefault("outstanding", {})[route] = {
            "sample": number, "currency": currency, "held_micros": held,
        }
    return bool(pending)


def run(live=None, *, rates_verified=False, sample_number=1, route="A"):
    if live == REPEAT:
        from .pilot_repeat import run_repeat
        return run_repeat(route, None, sample_number, live=live, rates_verified=rates_verified)
    if route in ("B", "C"):
        from .pilot_manual import run_manual

        values = settings() if active() else {}
        blockers = preflight(values, rates_verified=rates_verified, manual=True)
        ledger = Ledger(ROOT / ".g1-pilot" / "ledger.sqlite")
        return run_manual(route, sample_number, values, ledger, live=live, blockers=blockers[route])
    if route != "A":
        raise ValueError("unknown pilot route")
    if live not in (None, APPROVAL, FIRST_RETRY, FULL_HOLD):
        raise ValueError("unknown approval")
    retry = live == FIRST_RETRY
    eligible = range(1, 10) if live in (None, FULL_HOLD) else range(1, 7)
    if type(sample_number) is not int or sample_number not in eligible or (retry and sample_number != 1):
        raise ValueError("unsupported pilot case")
    if not active():
        return {"approval": live or APPROVAL, "blockers": preflight({}), "attempts": 0}
    values = settings()
    blockers = preflight(values, rates_verified=rates_verified)
    result = {"approval": live or APPROVAL, "blockers": blockers, "attempts": 0}
    ledger = Ledger(ROOT / ".g1-pilot" / "ledger.sqlite")
    if not live or live == FULL_HOLD:
        result["next_full_hold_sample"] = ledger.next_full_hold()
    if live == FULL_HOLD and not values.get("G1_DASHSCOPE_WORKSPACE_ID"):
        blockers["A"].append("missing_workspace")
    if retry and not ledger.first_retry_allowed():
        blockers["A"].append("first_retry_unavailable")
    result["a_attempts_used"] = ledger.attempts_used("A")
    if result["a_attempts_used"] >= 10:
        blockers["A"].append("attempt_limit_reached")
    for route in "ABC":
        if not _show_pending(ledger, result, route):
            continue
        if route == "A" and (live == FULL_HOLD or result["a_attempts_used"] >= 10
                             or not live and result["next_full_hold_sample"]):
            continue
        if not (live == FIRST_RETRY and route == "A"):
            blockers[route].append("billing_review_required")
    if values.get("G1_DASHSCOPE_WORKSPACE_ID", "").isdigit():
        result["notice"] = "compare_numeric_workspace_to_beijing_api_host"
    if not live or blockers["A"]:
        return result
    from .pilot_a import PilotModels

    sample = verified_samples()[sample_number - 1]
    workspace = "" if retry else values["G1_DASHSCOPE_WORKSPACE_ID"]
    models = PilotModels(values["G1_DASHSCOPE_API_KEY"], workspace, 0)
    with ledger.dispatch_lock():
        ledger.reserve("A", sample.number, approval=live)
        result["a_attempts_used"] = ledger.attempts_used("A")
        if live == FULL_HOLD:
            result["next_full_hold_sample"] = ledger.next_full_hold()
        _show_pending(ledger, result, "A")
        result["attempts"] = 1
        result["sample"] = sample.number
        result["billing_review_required"] = live != FULL_HOLD
        record_web_turn(sample, models, result)
    return result


def record_web_turn(sample, models, result):
    try:
        result.update(first_turn(sample, models, play))
    except TimeoutError:
        result["status"] = "timeout"
    except Exception:
        timed_out = any(stage["status"] == "timeout" for stage in models.stages.values())
        result["status"] = "timeout" if timed_out else "stopped"
    if "status" in result:
        failure = "timeout" if result["status"] == "timeout" else "error"
        result["trial"] = Trial(route="A", source="player_estimate", sample=sample.number,
                                kind=sample.kind, status=failure, end_ms=sample.end_ms).model_dump(
                                    exclude_none=True)
    result["usage"] = models.usage
    result["tls_setup_ms"] = models.tls_setup_ms
    result["stages"] = models.stages
    result["stages_attempted"] = len(models.calls)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--route", choices=["A", "B", "C", "D"], default="A")
    parser.add_argument("--mode", choices=["web", "manual", "local", "semantic", "buffered", "pause",
                                           "bounded", "transcript", "coach"])
    parser.add_argument("--live", choices=[APPROVAL, FIRST_RETRY, FULL_HOLD, MANUAL, REPEAT, COMPARE],
                        help="submit one case")
    parser.add_argument("--sample", type=int, choices=range(1, 11), default=1)
    parser.add_argument("--beijing-rates-verified", action="store_true",
                        help="account rates, taxes and caps were checked against G1")
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    try:
        if args.live in (None, REPEAT, COMPARE):
            from .pilot_repeat import run_repeat
            result = run_repeat(args.route, args.mode, args.sample, live=args.live,
                                rates_verified=args.beijing_rates_verified)
        elif args.mode:
            parser.error("--mode requires G1-03 or G1-04")
        else:
            result = run(args.live, rates_verified=args.beijing_rates_verified, sample_number=args.sample,
                         route=args.route)
    except Exception:
        parser.exit(2, "pilot stopped, check approval, samples, settings and outstanding holds\n")
    print(json.dumps(result, indent=2))
    if args.live and (result.get("trial", result).get("status") not in {"ok", "continued", "stopped"}
                      or not result.get("usage_checked", True)):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
