import asyncio
import json
import threading
import time
from dataclasses import replace

import httpx
import pytest

from backend.app.services.dialogue_models import Reply, Speech, Transcription
from experiments.realtime import pilot, pilot_a, pilot_budget, pilot_samples


def samples():
    return pilot_samples.compose([b"\x00\x10" * 5120] * 15)


def test_early_submit_cancels_only_one_request(monkeypatch):
    monkeypatch.setattr(pilot_a, "active", lambda: True)
    seen = []

    async def slow_request(request):
        seen.append(json.loads(request.content)["model"])
        await asyncio.sleep(2)
        pytest.fail("second phrase should cancel ASR")

    client = httpx.AsyncClient
    monkeypatch.setattr(pilot_a.httpx, "AsyncClient", lambda **kw: client(
        transport=httpx.MockTransport(slow_request), **kw))
    models = pilot_a.PilotModels("test-only", "ws-demo", 0)
    report = pilot.first_turn(samples()[6], models, lambda _: pytest.fail("no output expected"))
    assert seen == [pilot_a.ASR]
    assert report["trial"]["status"] == "cancelled"
    assert report["trial"]["commit_ms"] < report["trial"]["end_ms"]
    assert report["turn_cancelled"] and report["interrupted"]
    assert not report["reply_audio_received"]
    assert models.stages[pilot_a.ASR]["status"] == "cancelled"
    assert models._client is None


def test_completed_reply_only_returns_listening_when_interrupted(monkeypatch):
    models = pilot_a.PilotModels("test-only", "ws-demo", 0)
    calls = []

    async def transcribe(*args, **kwargs):
        calls.append("transcribe")
        models.stages[pilot_a.ASR] = {"status": "ok"}
        return Transcription("private", False, pilot_a.ASR)

    async def reply(*args, **kwargs):
        calls.append("reply")
        return Reply("private", False)

    async def synthesize(*args, **kwargs):
        calls.append("synthesize")
        return Speech(b"\x00\x10" * 12000, False, "audio/pcm")

    def player(pcm, on_start):
        start = time.monotonic()
        on_start(start)
        time.sleep(0.5)
        return start

    for method in (transcribe, reply, synthesize):
        monkeypatch.setattr(models, method.__name__, method)
    report = pilot.first_turn(samples()[7], models, player)
    assert calls == ["transcribe", "reply", "synthesize"]
    assert report["trial"]["status"] == "error"
    assert "stopped_ms" not in report["trial"]
    assert not report["stop_requested"]
    assert report["played_after_interrupt_ms"] > 0
    assert "private" not in json.dumps(report)


@pytest.mark.parametrize("silence_ms", [0, 400])
def test_interrupt_requires_real_stop_and_keeps_end_of_audio_separate(silence_ms):
    from experiments.realtime.pilot_observation import interrupt

    stop = threading.Event()
    case = replace(samples()[8], offset_from_play_ms=20)

    class Socket:
        events = iter(["interrupted", "listening"])

        def send_bytes(self, frame):
            assert len(frame) == pilot_samples.FRAME

        def send_json(self, command):
            assert command == {"type": "speech_started"}

        def receive_json(self):
            return {"event": next(self.events)}

    def player(pcm, on_start):
        start = time.monotonic()
        on_start(start)
        assert stop.wait(1)
        return start

    result = interrupt(Socket(), case, b"\x00\x10" * 24000, player, stop.set, time.monotonic(), silence_ms)
    assert result["stop_requested"]
    if silence_ms:
        assert result["before_first_voice"] and "stopped_ms" not in result
    else:
        assert result["stopped_ms"] >= result["interrupt_ms"]


def test_late_intervention_does_not_count_natural_end():
    from experiments.realtime.pilot_observation import interrupt

    def player(pcm, on_start):
        started = time.monotonic()
        on_start(started)
        return started

    result = interrupt(None, samples()[8], b"\x00\x10" * 2400, player, None, time.monotonic())
    assert result["ended_before_interrupt"]
    assert "stopped_ms" not in result and "interrupt_ms" not in result


def test_new_cases_require_full_hold_and_stop_at_ten(monkeypatch, tmp_path):
    monkeypatch.setattr(pilot, "active", lambda: True)
    monkeypatch.setattr(pilot_budget, "active", lambda now=None: True)
    monkeypatch.setattr(pilot, "ROOT", tmp_path)
    monkeypatch.setattr(pilot, "settings", lambda: {
        "G1_DASHSCOPE_API_KEY": "test-only", "G1_DASHSCOPE_WORKSPACE_ID": "ws-demo",
    })
    with pytest.raises(ValueError):
        pilot.run("G1-01", sample_number=7)
    with pytest.raises(ValueError):
        pilot.run("G1-01-A", sample_number=10)
    ledger = pilot_budget.Ledger(tmp_path / ".g1-pilot" / "ledger.sqlite")
    ledger.reserve("A", 1)
    ledger.reserve("A", 1, approval=pilot_budget.FIRST_RETRY)
    ledger.reserve("A", 2, approval=pilot_budget.ASR_CHECK)
    for n in range(3, 9):
        ledger.reserve("A", n, approval=pilot_budget.FULL_HOLD)
    monkeypatch.setattr(pilot, "verified_samples", samples)
    monkeypatch.setattr(pilot, "first_turn", lambda *args: {})
    result = pilot.run("G1-01-A", sample_number=9, rates_verified=True)
    assert result["attempts"] == 1 and result["next_full_hold_sample"] is None
    monkeypatch.setattr(pilot, "verified_samples", lambda: pytest.fail("no more dispatch"))
    for mode in (None, "G1-01-A"):
        blocked = pilot.run(mode, sample_number=9, rates_verified=True)
        assert blocked["blockers"]["A"] == ["attempt_limit_reached"]
        assert blocked["attempts"] == 0
