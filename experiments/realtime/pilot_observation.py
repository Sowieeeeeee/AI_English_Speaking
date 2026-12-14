"""Replay only frozen speech to the local WebSocket. Never commit another turn."""

import time
from concurrent.futures import Future, ThreadPoolExecutor

from .measure import Trial
from .pilot_samples import FRAME, MS, voiced


def send_frames(ws, pcm, origin, start_ms=0, end_ms=None):
    end_ms = len(pcm) // MS if end_ms is None else end_ms
    for ms in range(start_ms, end_ms, 20):
        time.sleep(max(0, origin + ms / 1000 - time.monotonic()))
        ws.send_bytes(pcm[ms * MS:(ms + 20) * MS])


def _speech_started(ws, first_frame):
    if not voiced(first_frame):
        raise ValueError("incorrect speech marker")
    ws.send_bytes(first_frame)
    started = time.monotonic()
    tick = time.perf_counter()
    ws.send_json({"type": "speech_started"})
    observed = set()
    for _ in range(8):
        name = ws.receive_json().get("event")
        if name == "listening":
            return started, observed, (time.perf_counter() - tick) * 1000
        if name not in {"transcription_final", "reply_text", "reply_audio", "turn_complete",
                        "turn_cancelled", "interrupted", "error"}:
            raise ValueError("unexpected event during interruption")
        observed.add(name)
    raise ValueError("no listening acknowledgement")


def resume(ws, case, commit, origin, sent):
    """Send the rest of a long pause and the continuation without resubmitting."""
    onset = case.gap_start_ms + case.gap_ms
    send_frames(ws, case.pcm, origin, commit + 20, onset)
    time.sleep(max(0, origin + onset / 1000 - time.monotonic()))
    start = onset * MS
    resumed, events, ack_ms = _speech_started(ws, case.pcm[start:start + FRAME])
    send_frames(ws, case.pcm, origin, onset + 20)
    audio = "reply_audio" in events
    cancelled = "turn_cancelled" in events and not audio and "error" not in events
    row = Trial(route="A", source="player_estimate", sample=case.number, kind=case.kind,
                status="cancelled" if cancelled else "error", end_ms=case.end_ms,
                commit_ms=(sent - origin) * 1000, premature=False if cancelled else None)
    return {
        "trial": row.model_dump(exclude_none=True), "resume_ms": (resumed - origin) * 1000,
        "ack_ms": ack_ms, "turn_cancelled": "turn_cancelled" in events,
        "interrupted": "interrupted" in events, "reply_audio_received": audio,
    }


def interrupt(ws, case, pcm, player, stop, origin, silence_ms=0):
    """Mirror the Web stop events. Never count the player's natural end as a stop."""
    ready = Future()

    def play_reply():
        try:
            player(pcm, ready.set_result)
            return time.monotonic()
        finally:
            if not ready.done():
                ready.set_exception(RuntimeError("player failed to start"))

    with ThreadPoolExecutor(max_workers=1) as worker:
        playback = worker.submit(play_reply)
        started = ready.result(timeout=2)
        offset = case.offset_from_play_ms / 1000
        expected_end = started + len(pcm) / 48000
        result = {"player_start_ms": (started - origin) * 1000, "stop_requested": False}
        time.sleep(max(0, started + offset - time.monotonic()))
        if playback.done() or time.monotonic() >= expected_end:
            playback.result()
            return {**result, "ended_before_interrupt": True}
        onset, events, ack_ms = _speech_started(ws, case.intervention[:FRAME])
        result["interrupt_ms"] = (onset - origin) * 1000
        result["ack_ms"] = ack_ms
        result["before_first_voice"] = onset < started + silence_ms / 1000
        result["stop_requested"] = bool(events & {"interrupted", "turn_cancelled"})
        if result["stop_requested"] and not playback.done():
            stop()
        send_frames(ws, case.intervention, onset, 20)
        end = playback.result()
        result["played_after_interrupt_ms"] = max(0, (end - onset) * 1000)
        if result["stop_requested"] and not result["before_first_voice"] and onset <= end < expected_end:
            result["stopped_ms"] = (end - origin) * 1000
        return result
