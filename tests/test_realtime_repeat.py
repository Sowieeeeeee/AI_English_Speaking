import asyncio
import json
import sqlite3
from array import array
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace

import pytest

from experiments.realtime import local_turn, pilot_budget as budget, pilot_repeat as repeated
from experiments.realtime.higgs import HiggsSession
from experiments.realtime.local_turn import Interruption, chunks_until_end, classify
from experiments.realtime.pilot_player import StreamPlayer
from experiments.realtime.pilot_samples import FRAME, MS, Stimulus
from experiments.realtime.protocol import Playback


def tone(ms):
    return b"\x00\x10" * (ms * 16)


def quiet(ms):
    return bytes(ms * MS)


@pytest.mark.parametrize("length,gap,expected", [(900, 900, 3400), (2200, 520, 4320), (2200, 600, 2800)])
def test_endpoint_uses_observed_prefix_only(length, gap, expected):
    pcm = tone(length) + quiet(gap) + tone(1000)
    sent = b"".join(chunks_until_end(pcm))
    assert len(sent) == expected * MS
    assert sent == pcm[:len(sent)].ljust(len(sent), b"\0")


def test_silence_never_produces_a_commit():
    with pytest.raises(ValueError):
        list(chunks_until_end(quiet(800)))


@pytest.mark.parametrize("pcm,actions", [
    (tone(20) + quiet(600), []),
    (tone(420) + quiet(500), [("duck", 40), ("restore", 920)]),
    (tone(220) + quiet(460) + tone(100), [("duck", 40), ("stop", 720)]),
    (tone(600), [("duck", 40), ("stop", 500)]),
])
def test_interruption_depends_on_audio_only(pcm, actions):
    gate = Interruption()
    seen = []
    for i in range(0, len(pcm), FRAME):
        event = gate.feed(pcm[i:i+FRAME])
        if event:
            seen.append((event, (i+FRAME)//MS))
        if event in ("stop", "restore"):
            break
    assert seen == actions


def test_output_ramps_and_preserves_original_audio():
    p = StreamPlayer()
    raw = tone(10)
    p.set_gain("duck", 3)
    down = array("h", p._apply_gain(raw, 3.12))
    assert down[0] > down[-1] == 512 and p._apply_gain(raw, 3.13) == b"\0\x02" * 160
    p.set_gain("restore", 3)
    up = array("h", p._apply_gain(raw, 4))
    assert up[0] < up[-1] == 4096 and p._apply_gain(raw, 5) == raw
    assert p.gain_times == {"duck_ms": 120, "restore_ms": 1000}


def test_pause_rewinds_only_buffered_samples_and_preserves_new_audio():
    p = StreamPlayer()
    calls = []
    p.stream = SimpleNamespace(abort=lambda: calls.append("abort"), start=lambda: calls.append("start"))
    p.feed(b"\x00\x10" * 480)
    p.position = 960
    p.output_blocks = [(1, 240, 240), (1.1, 480, 240)]
    p.pause_at_cursor(1.05)
    assert p.position == 480 and not p.output_blocks
    p.feed(tone(20))
    p.resume(1.1)
    assert calls == ["abort", "start"] and len(p.audio) == 1600 and p.position == 480


def test_prebuffer_releases_short_completed_response():
    p = StreamPlayer()
    p.buffer_ms = 400
    p.feed(tone(80))
    buf = bytearray(480)
    clock = SimpleNamespace(outputBufferDacTime=1, currentTime=1)
    status = SimpleNamespace(output_underflow=False)
    p._render(buf, 240, clock, status)
    assert not any(buf) and p.position == 0
    p.finished = True
    p._render(buf, 240, clock, status)
    assert any(buf) and p.position == 480


def test_early_commit_and_unverified_overlap_cannot_pass():
    case = Stimulus(8, "interrupt", tone(1000), intervention=tone(600))
    r = dict(input_ms=100, queued_at_injection=True, halt_ms=500, pending_at_stop=True, duck_ms=50)
    assert classify(case, r) == "premature_commit"
    r["input_ms"] = 800
    assert classify(case, r) == "stopped"
    for changed in ({"queued_at_injection": False}, {"pending_at_stop": False}, {"duck_ms": 600}):
        assert classify(case, r | changed) == "intervention_unverified"


@pytest.mark.parametrize("mode", ["pause", "buffered"])
@pytest.mark.parametrize("interrupt", [False, True])
def test_probe_keeps_backchannel_audio_local_and_only_cancels_confirmed_speech(monkeypatch, mode, interrupt):
    clock = SimpleNamespace(now=1.0)
    clock.perf_counter = lambda: clock.now
    monkeypatch.setattr(local_turn, "time", clock)

    async def wait(target):
        clock.now = target

    monkeypatch.setattr(local_turn, "wait_until", wait)
    player = StreamPlayer()
    player.first_voice = 1
    player.last_output = 3
    player.feed(tone(3000))
    player.output_blocks = [(1, 48000, 48000)]
    player.halt = lambda: clock.now
    events = []
    player.stream = SimpleNamespace(start=lambda: events.append("resume"))
    player.set_gain = lambda action, start: events.append(action)
    session = HiggsSession(lambda frame: events.append(frame["type"]), manual=True)
    session.connect()
    session.state = "ready"
    session.playback = Playback("reply", item_id="item", audio=bytearray(player.audio))
    case = Stimulus(8 if interrupt else 10, "interrupt" if interrupt else "backchannel",
                    tone(2000), intervention=tone(600 if interrupt else 420), offset_from_play_ms=300)
    report = {"mode": mode}

    async def flush():
        events.append("flush")

    asyncio.run(local_turn.observe_interruption(case, player, session, flush, report))
    expected = ["session.update"] + (["duck"] if mode == "buffered" else [])
    if interrupt:
        assert events == expected + ["response.cancel", "conversation.item.truncate", "flush"]
        assert report["halt_ms"] == (40 if mode == "pause" else 500)
    else:
        assert events == expected + ["restore" if mode == "buffered" else "resume"]
        assert "halt_ms" not in report and report["restore_decision_ms"] == 920


def test_duplicate_runs_survive_legacy_exhaustion_and_restart(tmp_path):
    path = tmp_path / "ledger.sqlite"
    ledger = budget.Ledger(path)
    for n in budget.NATURAL_CASES:
        ledger.reserve_natural(n, budget.NATURAL_START)
    for n in range(1, 16):
        current = budget.Ledger(path)
        attempt = current.reserve_repeat("B", "local", 2, budget.REPEAT_START)
        assert attempt == n
        current.finish_repeat(attempt, "timeout", {})
        with pytest.raises(ValueError):
            current.finish_repeat(attempt, "ok", {})
    assert ledger.natural_state() == (None, 300000)
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT count(*), sum(held), count(inputs) FROM repeat_attempts").fetchone() == (15, 375000, 0)
    for when in (budget.REPEAT_START - timedelta(seconds=1), budget.END - timedelta(seconds=29)):
        with pytest.raises(ValueError):
            ledger.reserve_repeat("B", "local", 2, when)


def test_repeat_stays_offline_by_default(monkeypatch, tmp_path):
    monkeypatch.setattr(repeated, "ROOT", tmp_path)
    monkeypatch.setattr(repeated, "repeat_active", lambda: False)
    monkeypatch.setattr(repeated, "settings", lambda: pytest.fail("read secrets after expiry"))
    assert repeated.run_repeat("B", "local", 7, live="G1-03")["attempts"] == 0
    monkeypatch.setattr(repeated, "repeat_active", lambda: True)
    monkeypatch.setattr(repeated, "settings", lambda: {"G1_BOSON_API_KEY": "fake-only"})
    monkeypatch.setattr(repeated, "verified_samples", lambda: pytest.fail("reached live path"))
    for route, mode, number in [("A", "web", 1), ("B", "local", 7), ("C", "manual", 2)]:
        assert repeated.run_repeat(route, mode, number)["attempts"] == 0
    for route, mode, number in [("A", "manual", 1), ("B", "semantic", 5), ("C", "semantic", 2),
                                ("B", "local", True), ("C", "local", 11)]:
        with pytest.raises(ValueError):
            repeated.run_repeat(route, mode, number, live="G1-03")
    assert not list(tmp_path.iterdir())


def test_one_explicit_dispatch_per_command(monkeypatch, tmp_path):
    monkeypatch.setattr(repeated, "ROOT", tmp_path)
    monkeypatch.setattr(budget, "repeat_active", lambda now=None: True)
    monkeypatch.setattr(repeated, "repeat_active", lambda: True)
    monkeypatch.setattr(repeated, "settings", lambda: {"G1_BOSON_API_KEY": "fake-only"})
    monkeypatch.setattr(repeated, "preflight", lambda *args, **kw: {"B": []})
    monkeypatch.setattr(repeated, "StreamPlayer", nullcontext)
    monkeypatch.setattr(repeated, "verified_samples", lambda: [Stimulus(1, "normal", tone(1000))])
    calls = []

    async def fake(route, mode, case, values, player, report):
        calls.append(case.number)
        if len(calls) == 1:
            raise TimeoutError
        report.update(status="ok", usage={"input_tokens": 35, "output_tokens": 50})

    monkeypatch.setattr(repeated, "measure", fake)
    for i, status in enumerate(("timeout", "ok"), 1):
        result = repeated.run_repeat("B", "local", 1, live="G1-03")
        assert len(calls) == i == result["attempt"] and result["status"] == status
        assert "fake-only" not in json.dumps(result)
        assert result["usage_checked"] == (i == 2)
