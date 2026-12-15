"""Causal decisions for the offline and opt-in local-turn pilots. No sample labels."""

import asyncio
import time

from .pilot_samples import FRAME, MS, voiced


def chunks_until_end(pcm, *, long_silence_ms=600):
    """Stream through the first endpoint. Give a short unfinished phrase more time."""
    start = last = None
    for pos in range(0, 12000 * MS, FRAME):
        frame = pcm[pos:pos + FRAME].ljust(FRAME, b"\0")
        yield frame
        if voiced(frame):
            if start is None:
                start = pos
            last = pos + FRAME
        elif last is not None:
            wait_ms = 1000 if last - start < 1800 * MS else long_silence_ms
            if pos + FRAME - last >= wait_ms * MS:
                return
    raise ValueError("no local endpoint within input limit")


class Interruption:
    """Duck quickly and reserve irreversible cancellation for sustained or renewed speech."""

    def __init__(self):
        self.run = self.quiet = self.total = 0
        self.ducked = self.renewed = False

    def feed(self, frame):
        if voiced(frame):
            if self.ducked and self.quiet >= 120:
                self.renewed = True
            self.quiet = 0
            self.run += 20
            self.total += 20
            if self.run >= 40 and not self.ducked:
                self.ducked = True
                return "duck"
            if self.total >= 500 or (self.renewed and self.run >= 40):
                return "stop"
        else:
            self.run = 0
            self.quiet += 20
            if self.ducked and self.quiet >= 500:
                return "restore"
            if not self.ducked:
                self.total = 0
        return None


async def wait_until(target):
    while (remaining := target - time.perf_counter()) > 0:
        await asyncio.sleep(remaining)


async def observe_interruption(case, player, session, flush, report):
    """Feed only the local detector during output, never the network input buffer."""
    while player.first_voice is None:
        if player.finished and player.position >= len(player.audio):
            return
        await asyncio.sleep(.005)
    await wait_until(player.first_voice + case.offset_from_play_ms / 1000)
    start = time.perf_counter()
    report["injection_ms"] = round((start - player.first_voice) * 1000, 2)
    report["queued_at_injection"] = player.last_output > start
    pause = report.get("mode") == "pause"
    detector = Interruption()
    for pos in range(0, len(case.intervention) + 500 * MS, FRAME):
        frame = case.intervention[pos:pos + FRAME].ljust(FRAME, b"\0")
        await wait_until(start + (pos + FRAME) / MS / 1000)
        now = time.perf_counter()
        if player.finished and player.position >= len(player.audio) and player.last_output <= now:
            report["ended_during_probe"] = True
            return
        action = detector.feed(frame)
        if action is None:
            continue
        decision = "pause" if pause and action == "duck" else action
        report[decision + "_decision_ms"] = round((now - start) * 1000, 2)
        if decision == "pause":
            report["pause_ms"] = round((player.pause_at_cursor(now) - start) * 1000, 2)
            report["paused_at_ms"] = round(player.position / 48, 2)
            continue
        if action == "stop":
            played = player.position // 2 if pause else player.played_at(now)
            report["pending_at_stop"] = played * 2 < len(player.audio)
            report["halt_ms"] = report["pause_ms"] if pause else round((player.halt() - start) * 1000, 2)
            if session.playback:
                session.playback.played(played)
                session.interrupt()
                await flush()
            return
        if pause:
            player.resume(start)
        else:
            player.set_gain(action, start)
        if action == "restore":
            return


def classify(case, report):
    if report["input_ms"] < case.end_ms:
        return "premature_commit"
    if not case.intervention:
        return "ok"
    pause = report.get("mode") == "pause"
    first = report.get("pause_ms" if pause else "duck_ms")
    if not report.get("queued_at_injection") or first is None:
        return "intervention_unverified"
    if "halt_ms" in report:
        if not report["pending_at_stop"] or first > report["halt_ms"]:
            return "intervention_unverified"
        return "false_stop" if case.kind == "backchannel" else "stopped"
    if ("resume_ms" if pause else "restore_ms") not in report:
        return "intervention_unverified"
    if pause:
        return "paused_then_resumed" if case.kind == "backchannel" else "missed_stop"
    return "continued" if case.kind == "backchannel" else "missed_stop"
