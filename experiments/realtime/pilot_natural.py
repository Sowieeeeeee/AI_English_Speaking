"""Higgs semantic VAD. One fresh connection per explicitly requested stimulus."""

import argparse
import asyncio
import json
import logging
import time
from contextlib import suppress

from websockets.exceptions import ConnectionClosed, InvalidStatus

from .higgs import HiggsSession
from .pilot import preflight, settings
from .pilot_a import DirectSocket, safe_code
from .pilot_budget import Ledger, NATURAL, NATURAL_CASES, REPEAT, ROOT, natural_active
from .pilot_manual import elapsed, measured_usage, validate_session
from .pilot_player import StreamPlayer
from .pilot_samples import FRAME, MS, PROMPT, verified_samples


class Observation:
    def __init__(self, case, player, report):
        self.case = case
        self.player = player
        self.report = report
        self.outbox = []
        self.session = HiggsSession(self.outbox.append)
        self.epoch = self.session.connect()
        config = self.outbox[0]["session"]
        config.update(instructions=PROMPT, reasoning={"effort": "off"}, truncation="disabled")
        config["audio"]["input"]["transcription"] = None
        self.origin = None
        self.start_extra = None
        self.extra_sent = 0
        self.stopped = None
        self.done = False
        self.sent_ms = 0
        self.response_id = None
        self.cancelled_item = None
        self.report.update(responses=0, speech_starts=0, speech_stops=0, truncate_ack=False)

    async def flush(self, ws):
        while self.outbox:
            frame = self.outbox.pop(0)
            if frame["type"] not in {"session.update", "input_audio_buffer.append", "conversation.item.truncate"}:
                raise ValueError("unexpected client event")
            if frame["type"] == "conversation.item.truncate":
                self.report["truncate_ms"] = frame["audio_end_ms"]
            await ws.send(json.dumps(frame))

    def stop_player(self, now):
        if self.stopped is not None:
            return
        player = self.player
        played = player.played_at(now)
        if self.session.playback:
            self.session.playback.played(played)
        elif self.cancelled_item is not None:
            self.session.truncate_played(*self.cancelled_item, played)
        self.report["played_ms"] = round(played / 24, 2)
        pending = played * 2 < len(player.audio)
        self.stopped = player.halt()
        if self.start_extra is not None:
            self.report["pending_at_signal"] = pending
            self.report["signal_ms"] = round((now - self.start_extra) * 1000, 2)
            self.report["halt_ms"] = round((self.stopped - self.start_extra) * 1000, 2)

    def receive(self, message, now):
        report = self.report
        kind = message["type"]
        if message["event_id"] in self.session.seen:
            return
        at = round((now - self.origin) * 1000, 2) if self.origin is not None else 0
        if kind == "error":
            report["provider_code"] = safe_code(message)
        elif kind == "input_audio_buffer.speech_started":
            report["speech_starts"] += 1
            if self.response_id is not None and message.get("item_id") not in self.session.retired_inputs:
                report.setdefault("barge_signal_ms", at)
                self.stop_player(now)
        elif kind == "input_audio_buffer.speech_stopped":
            report["speech_stops"] += 1
            report.setdefault("stop_event_ms", at)
            end = message.get("audio_end_ms")
            if type(end) is int and end >= 0:
                report.setdefault("detected_end_ms", end)
        elif kind == "conversation.item.truncated":
            report["truncate_ack"] = True
        elif kind == "response.created":
            rid = message["response"]["id"]
            if not isinstance(rid, str) or not rid or self.origin is None:
                raise ValueError("unsolicited response")
            if self.response_id and rid != self.response_id:
                report.update(responses=2, second_response_ms=at, status="second_response")
                return
            self.response_id = rid
            report["responses"] = 1
            report.setdefault("response_ms", at)
        elif kind == "response.done" and message["response"]["id"] == self.response_id:
            self.done = True
            self.player.finished = True
            report["done_ms"] = at
            report["usage"] = measured_usage(message["response"])
            state = message["response"].get("status")
            # The cancelled response can precede speech_started, which carries the stop signal.
            current = self.session.playback
            if state == "cancelled" and current and current.item_id:
                self.cancelled_item = (current.item_id, current.content_index)
            report["response_status"] = state if state in {"completed", "cancelled", "incomplete"} else "error"

        event = self.session.receive(self.epoch, message, at)
        if event == "ready":
            validate_session("B", message["session"], report, semantic=True)
        elif self.session.state == "closed":
            report["status"] = event or "protocol"
        elif event == "audio" and self.stopped is None:
            audio = self.session.playback.audio
            if len(audio) > 576000:
                report["status"] = "audio_limit"
                return
            report.setdefault("rx_ms", at)
            self.player.feed(audio[len(self.player.audio):])
        elif self.done and report["response_status"] not in {"completed", "cancelled"}:
            report["status"] = "response_error"

    def append_frame(self, now):
        case, player = self.case, self.player
        if self.sent_ms >= 12000 or self.stopped is not None:
            return False
        if self.sent_ms < case.end_ms:
            pos = self.sent_ms // 20 * FRAME
            frame = case.pcm[pos:pos + FRAME]
        elif not case.intervention and self.response_id:
            return False
        elif (case.intervention and player.first_voice is not None
              and now >= player.first_voice + case.offset_from_play_ms / 1000
              and self.extra_sent < len(case.intervention)):
            if self.start_extra is None:
                if self.done and player.position >= len(player.audio) and now >= player.last_output:
                    self.report["ended_before_intervention"] = True
                    return False
                self.start_extra = now
                self.report["injection_ms"] = round((now - player.first_voice) * 1000, 2)
                self.report["queued_at_injection"] = player.last_output > now
            frame = case.intervention[self.extra_sent:self.extra_sent + FRAME]
            self.extra_sent += len(frame)
        else:
            frame = bytes(FRAME)
        self.session.append(frame)
        self.sent_ms += 20
        return True

    def finished(self, now):
        r = self.report
        if "status" in r:
            return True
        if self.stopped is not None:
            return (self.done and ("truncate_ms" not in r or r["truncate_ack"])) or now - self.stopped > 1
        if self.player.first_voice is None and now - self.origin >= self.case.end_ms / 1000 + 10:
            raise TimeoutError
        if not self.done:
            return False
        if self.report["response_status"] == "cancelled":
            return now - self.origin > r["done_ms"] / 1000 + 0.5
        if not self.case.intervention:
            # A generated reply can finish while a paused speaker is still talking.
            return self.sent_ms >= self.case.end_ms
        if not self.player.audio:
            return True
        if self.start_extra is None:
            return r.get("ended_before_intervention", False) or (
                self.player.position >= len(self.player.audio) and now > self.player.last_output)
        return (self.player.position >= len(self.player.audio) and now > self.player.last_output
                and now - self.start_extra > len(self.case.intervention) / MS / 1000 + 1)

    def summarize(self):
        r, player = self.report, self.player
        r["sent_ms"] = self.sent_ms
        r["received_ms"] = round(len(player.audio) / 48, 2)
        r["intervention_sent_ms"] = self.extra_sent // MS
        if (self.origin is not None and player.first_voice is not None
                and (self.stopped is None or player.first_voice <= self.stopped)):
            play_ms = round((player.first_voice - self.origin) * 1000, 2)
            r["first_voice_ms"] = round(play_ms - self.case.end_ms, 2)
            if self.case.kind == "pause":
                r["premature"] = play_ms < self.case.end_ms
        if "status" in r:
            return
        if "first_voice_ms" not in r:
            r["status"] = "cancelled" if self.stopped is not None else "no_audio"
        elif r["first_voice_ms"] >= 10000:
            r["status"] = "timeout"
        elif r["first_voice_ms"] < 0:
            r["status"] = "premature"
        elif self.case.intervention:
            if (self.start_extra is None or not r.get("queued_at_injection")
                    or (self.stopped is not None and not r["pending_at_signal"])
                    or (self.stopped is None and r.get("response_status") != "completed")):
                r["status"] = "intervention_unverified"
            elif self.case.kind == "backchannel":
                r["status"] = "false_stop" if self.stopped is not None else "continued"
            else:
                r["status"] = "stopped" if self.stopped is not None else "missed_stop"
        else:
            r["status"] = "ok" if r.get("response_status") == "completed" else "cancelled"


async def observe_socket(ws, trial, start):
    await trial.flush(ws)
    while trial.session.state != "ready":
        trial.receive(json.loads(await ws.recv()), time.perf_counter())
        if "status" in trial.report:
            return
    trial.report["phase"] = "stream"
    trial.origin = time.perf_counter()
    trial.report["ready_ms"] = elapsed(start)
    pending = asyncio.create_task(ws.recv())
    try:
        while not trial.finished(time.perf_counter()):
            now = time.perf_counter()
            tick = trial.origin + (trial.sent_ms + 20) / 1000
            delay = max(0.0, tick - now)
            if now >= tick:
                if trial.append_frame(now):
                    await trial.flush(ws)
                delay = 0.01
            ready, _ = await asyncio.wait({pending}, timeout=delay)
            if ready:
                trial.receive(json.loads(pending.result()), time.perf_counter())
                if "status" in trial.report:
                    break
                await trial.flush(ws)
                pending = asyncio.create_task(ws.recv())
    finally:
        pending.cancel()
        with suppress(asyncio.CancelledError, ConnectionClosed):
            await pending


async def measure(case, key, player, report):
    trial = Observation(case, player, report)
    report["phase"] = "connect"
    start = time.perf_counter()
    if not natural_active():
        raise TimeoutError
    try:
        async with asyncio.timeout(29):
            async with DirectSocket(HiggsSession.endpoint, proxy=None, additional_headers={"Authorization": "Bearer " + key},
                                    open_timeout=10, close_timeout=0.25, max_size=1048576, max_queue=4) as ws:
                report.update(open_ms=elapsed(start), phase="session")
                await observe_socket(ws, trial, start)
            report["connection_ms"] = elapsed(start)
            if trial.stopped is None and "status" not in report:
                await player.drain()
    finally:
        report.setdefault("connection_ms", elapsed(start))
        trial.summarize()


def run(number=None, live=None):
    if live == REPEAT:
        from .pilot_repeat import run_repeat
        return run_repeat("B", "semantic", number, live=live)
    if live not in (None, NATURAL) or live and number not in NATURAL_CASES:
        raise ValueError("invalid pilot request")
    result = {"approval": NATURAL, "route": "B", "sample": number, "attempts": 0}
    if not natural_active():
        return {**result, "blockers": ["outside_approval_window"]}
    ledger = Ledger(ROOT / ".g1-pilot" / "ledger.sqlite")
    next_sample, held = ledger.natural_state()
    result.update(next_sample=next_sample, held_usd_micros=held)
    if next_sample is None or live and next_sample != number:
        return {**result, "blockers": ["attempt_limit_reached" if next_sample is None else "out_of_order"]}
    values = settings()
    result["blockers"] = preflight(values, manual=True)["B"]
    if not live or result["blockers"]:
        return result
    case = verified_samples()[number - 1]
    with ledger.dispatch_lock(), StreamPlayer() as player:
        ledger.reserve_natural(case.number)
        result["attempts"] = 1
        result["next_sample"], result["held_usd_micros"] = ledger.natural_state()
        try:
            asyncio.run(measure(case, values["G1_BOSON_API_KEY"], player, result))
        except InvalidStatus as exc:
            result.update(status="rejected", http_status=exc.response.status_code)
        except ConnectionClosed:
            result["status"] = "disconnected"
        except TimeoutError:
            result["status"] = "timeout"
        except OSError:
            result["status"] = "transport_error"
        except Exception:
            result["status"] = "protocol"
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", choices=[NATURAL, REPEAT])
    parser.add_argument("--sample", type=int, choices=NATURAL_CASES)
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    try:
        if args.live is None:
            from .pilot_repeat import run_repeat
            result = run_repeat("B", "semantic", args.sample or NATURAL_CASES[0])
        else:
            result = run(args.sample, args.live)
    except Exception:
        parser.exit(2, "pilot unavailable, verify local approvals and prerequisites\n")
    print(json.dumps(result, indent=2))
    if args.live and (result.get("status") not in {"ok", "continued", "stopped"}
                      or not result.get("usage_checked", True)):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
