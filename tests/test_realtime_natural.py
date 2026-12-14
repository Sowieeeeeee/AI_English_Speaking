import asyncio
import base64
import json
import sqlite3
import time
from datetime import timedelta

import pytest

from experiments.realtime import pilot_budget as budget, pilot_natural as natural
from experiments.realtime.pilot_player import StreamPlayer
from experiments.realtime.pilot_samples import MS, Stimulus, compose


def test_natural_approval_preserves_prior_holds(tmp_path, monkeypatch):
    ledger = budget.Ledger(tmp_path / "ledger.sqlite")
    assert ledger.natural_state() == (2, 0)
    ledger.reserve("B", 1, budget.START, approval=budget.MANUAL)
    assert budget.natural_active(budget.NATURAL_START)
    for when in (budget.NATURAL_START - timedelta(seconds=1), budget.END - timedelta(seconds=29)):
        with pytest.raises(ValueError):
            ledger.reserve_natural(2, when)
    for n in (1, 3, 6, 11, True):
        with pytest.raises(ValueError):
            ledger.reserve_natural(n, budget.NATURAL_START)
    for i, n in enumerate((2, 6, 7, 8, 9, 10)):
        assert ledger.natural_state() == (n, i * 50000)
        if n == 10:
            with monkeypatch.context() as patch:
                patch.setattr(budget, "NATURAL_CAP", 299999)
                with pytest.raises(ValueError):
                    ledger.reserve_natural(10, budget.NATURAL_START)
        ledger.reserve_natural(n, budget.NATURAL_START)
        with pytest.raises(ValueError):
            ledger.reserve_natural(n, budget.NATURAL_START)
    assert ledger.natural_state() == (None, 300000)
    assert ledger.pending("B") == (1, "USD", 25000)
    with sqlite3.connect(ledger.path) as db:
        assert db.execute("SELECT count(settled) FROM natural_attempts").fetchone()[0] == 0


def test_natural_preflight_and_expiry_never_dispatch(monkeypatch, tmp_path):
    monkeypatch.setattr(natural, "ROOT", tmp_path)
    monkeypatch.setattr(natural, "settings", lambda: pytest.fail("read a credential"))
    monkeypatch.setattr(natural, "natural_active", lambda: False)
    assert natural.run(2, "G1-02")["attempts"] == 0
    with pytest.raises(ValueError):
        natural.run(2, "G1-01")
    monkeypatch.setattr(natural, "natural_active", lambda: True)
    assert natural.run(8, "G1-02")["attempts"] == 0
    monkeypatch.setattr(natural, "settings", lambda: {})
    monkeypatch.setattr(natural, "verified_samples", lambda: pytest.fail("reached live stage"))
    assert natural.run()["attempts"] == natural.run(2, "G1-02")["attempts"] == 0
    assert not list(tmp_path.iterdir())


def test_played_cursor_excludes_output_delay_and_starvation():
    p = StreamPlayer()
    p.output_blocks = [(1.0, 240, 240), (1.2, 480, 240)]
    assert p.played_at(.99) == 0
    assert p.played_at(1.1) == 240
    assert 359 <= p.played_at(1.205) <= 360
    assert p.played_at(1.3) == 480


def observe(number=8):
    case = compose([b"\x00\x10" * 8000] * 15)[number-1]
    p = StreamPlayer()
    trial = natural.Observation(case, p, {})
    config = trial.outbox.pop()["session"]
    assert config["audio"]["input"]["turn_detection"] == {"type": "semantic_vad"}
    assert config["audio"]["input"]["transcription"] is None
    assert config["max_output_tokens"] == 512 and config["reasoning"]["effort"] == "off"
    config["model"] = "higgs-realtime-1.5"
    trial.receive(dict(type="session.created", event_id="e1", session=config), 0)
    trial.origin = 1
    trial.receive(dict(type="input_audio_buffer.speech_started", event_id="e2", item_id="a"), 1.1)
    trial.receive(dict(type="input_audio_buffer.speech_stopped", event_id="e3", item_id="a"), 2)
    trial.receive(dict(type="response.created", event_id="e4", response={"id": "r1"}), 2.1)
    trial.receive(dict(type="response.output_audio.delta", event_id="e5", response_id="r1",
                       item_id="private", content_index=0,
                       delta=base64.b64encode(b"\x01\x02" * 24000).decode()), 2.2)
    return trial


@pytest.mark.parametrize("number,expected", [(8, "stopped"), (9, "stopped"), (10, "false_stop")])
def test_barge_in_truncates_at_played_samples_and_ignores_late_audio(number, expected):
    trial = observe(number)
    p = trial.player
    p.first_voice = 3.0
    p.last_output = 4.0
    p.output_blocks = [(3.0, 24000, 24000)]
    trial.sent_ms = trial.case.end_ms
    onset = 3 + trial.case.offset_from_play_ms / 1000
    trial.append_frame(onset)
    assert trial.start_extra == onset
    p.halt = lambda: onset + .13
    trial.receive(dict(type="input_audio_buffer.speech_started", event_id="e6", item_id="b"), onset+.125)
    assert trial.outbox[-1]["type"] == "conversation.item.truncate"
    assert abs(trial.outbox[-1]["audio_end_ms"] - trial.case.offset_from_play_ms - 125) <= 1
    assert trial.report["halt_ms"] == 130
    trial.receive(dict(type="response.output_audio.delta", event_id="e7", response_id="r1"), 4)
    assert len(p.audio) == 48000
    trial.receive(dict(type="conversation.item.truncated", event_id="e8"), 4)
    trial.receive(dict(type="response.done", event_id="e9", response={
        "id": "r1", "status": "cancelled", "usage": {"input_tokens": 11, "output_tokens": 7}}), 4)
    assert trial.finished(4)
    trial.summarize()
    assert trial.report["status"] == expected
    assert "private" not in json.dumps(trial.report)
    assert trial.report["usage"] == {"input_tokens": 11, "output_tokens": 7}


def test_second_distinct_reply_ends_trial_immediately():
    trial = observe()
    trial.receive(dict(type="response.created", event_id="e6", response={"id": "r1"}), 3)
    assert trial.report["responses"] == 1
    trial.receive(dict(type="response.created", event_id="e7", response={"id": "other"}), 3.2)
    assert trial.finished(3.2) and trial.report["status"] == "second_response"
    assert trial.session.playback.response_id == "r1"


def test_cancelled_before_speech_started_truncates_using_audible_cursor():
    trial = observe()
    trial.player.output_blocks = [(3, 24000, 24000)]
    trial.player.halt = lambda: 3.251
    trial.receive(dict(type="response.done", event_id="e6", response={
        "id": "r1", "status": "cancelled"}), 3.249)
    trial.receive(dict(type="input_audio_buffer.speech_started", event_id="e7", item_id="b"), 3.25)
    assert trial.outbox == [{"type": "conversation.item.truncate", "item_id": "private",
                             "content_index": 0, "audio_end_ms": 250}]
    assert "private" not in json.dumps(trial.report)


def test_pause_distinguishes_submission_from_actual_early_voice():
    trial = observe(7)
    trial.player.first_voice = trial.origin + trial.case.end_ms / 1000 - .1
    trial.summarize()
    assert trial.report["premature"] and trial.report["first_voice_ms"] == -100
    assert trial.report["status"] == "premature"


def test_completed_reply_does_not_cut_off_resumed_input():
    trial = observe(7)
    trial.receive(dict(type="response.done", event_id="e6", response={
        "id": "r1", "status": "completed"}), 2.3)
    trial.sent_ms = trial.case.end_ms - 20
    assert not trial.finished(2.31)
    assert trial.append_frame(2.32)
    assert trial.finished(2.32)


@pytest.mark.parametrize("cancelled", [True, False])
def test_no_credit_for_cancel_without_signal_or_signal_after_empty_queue(cancelled):
    trial = observe(10)
    p = trial.player
    p.first_voice, p.last_output = 3, 4
    p.output_blocks = [(3, 24000, 24000)]
    trial.sent_ms = trial.case.end_ms
    trial.append_frame(3.31)
    trial.receive(dict(type="response.done", event_id="e6", response={
        "id": "r1", "status": "cancelled" if cancelled else "completed"}), 3.4)
    if not cancelled:
        p.halt = lambda: 4.11
        trial.receive(dict(type="input_audio_buffer.speech_started", event_id="e7", item_id="b"), 4.1)
    trial.summarize()
    assert trial.report["status"] == "intervention_unverified"


def test_semantic_exchange_never_sends_a_commit_or_create():
    class Socket:
        def __init__(self):
            self.sent = []
            self.queue = asyncio.Queue()

        async def send(self, data):
            event = json.loads(data)
            self.sent.append(event["type"])
            if event["type"] == "session.update":
                config = event["session"]
                config["model"] = "higgs-realtime-1.5"
                await self.queue.put(dict(type="session.created", event_id="a", session=config))
            elif len(self.sent) == 3:
                for item in [
                    dict(type="input_audio_buffer.speech_started", item_id="in"),
                    dict(type="input_audio_buffer.speech_stopped", item_id="in"),
                    dict(type="response.created", response={"id": "r"}),
                    dict(type="response.output_audio.delta", item_id="out", response_id="r",
                         content_index=0, delta=base64.b64encode(bytes(960)).decode()),
                    dict(type="response.done", response={"id": "r", "status": "completed"}),
                ]:
                    await self.queue.put({**item, "event_id": item["type"]})

        async def recv(self):
            return json.dumps(await self.queue.get())

    ws = Socket()
    trial = natural.Observation(Stimulus(2, "normal", bytes(880 * MS)), StreamPlayer(), {})
    asyncio.run(asyncio.wait_for(natural.observe_socket(ws, trial, time.perf_counter()), 1))
    assert trial.report["responses"] == 1 and trial.done
    assert trial.sent_ms == trial.case.end_ms
    assert set(ws.sent) == {"session.update", "input_audio_buffer.append"}
    trial.summarize()
    assert trial.report["status"] == "no_audio"


def test_no_frames_after_12_seconds_and_no_extra_command():
    trial = observe(7)
    trial.sent_ms = 12000
    assert not trial.append_frame(100)
    trial.outbox.append({"type": "response.create"})
    with pytest.raises(ValueError):
        asyncio.run(trial.flush(None))


def test_injection_in_a_playback_gap_cannot_pass_even_if_audio_later_resumes():
    trial = observe()
    p = trial.player
    p.first_voice, p.last_output = 3, 3.2
    trial.sent_ms = trial.case.end_ms
    assert trial.append_frame(3.31)
    assert trial.report["queued_at_injection"] is False
    p.output_blocks = [(3.55, 9600, 4800)]
    p.halt = lambda: 3.71
    trial.receive(dict(type="input_audio_buffer.speech_started", event_id="e6", item_id="b"), 3.7)
    trial.summarize()
    assert trial.report["pending_at_signal"] is True
    assert trial.report["status"] == "intervention_unverified"
    assert trial.report["signal_ms"] == 390 and trial.report["halt_ms"] == 400


def test_exhaustion_blocks_live_mode_before_reading_any_key(tmp_path, monkeypatch):
    monkeypatch.setattr(natural, "ROOT", tmp_path)
    monkeypatch.setattr(natural, "natural_active", lambda: True)
    monkeypatch.setattr(natural, "settings", lambda: pytest.fail("read a credential"))
    ledger = budget.Ledger(tmp_path / ".g1-pilot" / "ledger.sqlite")
    for n in budget.NATURAL_CASES:
        ledger.reserve_natural(n, budget.NATURAL_START)
    for n in budget.NATURAL_CASES:
        report = natural.run(n, "G1-02")
        assert report["attempts"] == 0 and report["next_sample"] is None
        assert report["blockers"] == ["attempt_limit_reached"]
        assert report["held_usd_micros"] == 300000
