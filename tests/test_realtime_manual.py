import asyncio
import base64
import json
import sqlite3
import time
from types import SimpleNamespace

import pytest

from experiments.realtime import pilot, pilot_budget as budget, pilot_manual as manual
from experiments.realtime.pilot_player import StreamPlayer
from experiments.realtime.pilot_samples import MS, PROMPT, Stimulus


def test_manual_holds_are_independent_and_require_measured_usage(tmp_path):
    ledger = budget.Ledger(tmp_path / "test.sqlite")
    for route, number in (("A", 1), ("B", 2), ("C", 2)):
        with pytest.raises(ValueError):
            ledger.reserve(route, number, budget.START, approval=budget.MANUAL)
    for route in ("B", "C"):
        ledger.reserve(route, 1, budget.START, approval=budget.MANUAL)
        assert ledger.next_manual(route) is None
        with pytest.raises(ValueError):
            ledger.reserve(route, 2, budget.START, approval=budget.MANUAL)
    ledger.check_usage("C", 1, 200, 55)
    assert ledger.next_manual("C") is None
    for inputs, outputs in ((None, 1), (0, 1), (True, 1), (1, -1), (16385, 10), (25, 513)):
        with pytest.raises(ValueError):
            ledger.check_usage("B", 1, inputs, outputs)
        assert ledger.next_manual("B") is None
    for n in range(1, 11):
        if n > 1:
            assert ledger.next_manual("B") == n
            ledger.reserve("B", n, budget.START, approval=budget.MANUAL)
        ledger.check_usage("B", n, 250, 25)
    assert ledger.next_manual("B") is None
    assert ledger.pending("B") == (None, "USD", 250000)
    assert ledger.pending("C") == (1, "CNY", 2270000)
    with sqlite3.connect(ledger.path) as db:
        assert db.execute("SELECT count(settled) FROM attempts").fetchone() == (0,)


class Player(StreamPlayer):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def feed(self, pcm):
        super().feed(pcm)
        self.first_write = self.first_voice = time.perf_counter()

    async def drain(self):
        pass


class Connection:
    def __init__(self, route, mode):
        self.route = route
        self.mode = mode
        self.sent = []
        self.inbox = []
        self.serial = 0
        if route == "C":
            self.emit("session.created", session={"model": manual.MODELS[route]})

    def emit(self, kind, **fields):
        self.serial += 1
        self.inbox.append(json.dumps(dict(event_id=str(self.serial), type=kind, **fields)))

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        pass

    async def send(self, message):
        frame = json.loads(message)
        kind = frame["type"]
        self.sent.append(frame)
        if kind == "session.update":
            config = frame["session"]
            assert config["instructions"] == PROMPT
            source = config["audio"]["input"] if self.route == "B" else config
            assert source["turn_detection"] is None
            if self.mode == "auto":
                source["turn_detection"] = {"type": "server_vad"}
            if self.mode == "bad_rate":
                config["audio"]["input"]["format"] = {}
            if self.mode == "refused":
                self.emit("error", error={"code": "InvalidApiKey", "message": "private-value"})
                return
            config["model"] = manual.MODELS[self.route]
            if self.mode == "unknown_model":
                del config["model"]
            if self.mode == "no_limit":
                config.pop("max_output_tokens", None)
                config.pop("max_tokens", None)
            self.emit("session.created" if self.route == "B" else "session.updated", session=config)
        elif kind == "input_audio_buffer.commit":
            self.emit("input_audio_buffer.committed", item_id="private-value")
        elif kind == "response.create":
            self.emit("response.created", response={"id": "one"})
            if self.mode == "extra":
                self.emit("response.created", response={"id": "two"})
            audio = b"\x00\x10" * (288001 if self.mode == "long" else 480)
            self.emit("response.output_audio.delta" if self.route == "B" else "response.audio.delta",
                      item_id="item", response_id="one", content_index=0,
                      delta=base64.b64encode(audio).decode())
            if self.mode == "stalled":
                return
            usage = {} if self.mode == "missing" else {"input_tokens": 111, "output_tokens": 78}
            self.emit("response.done", response={"id": "one", "status": "completed", "usage": usage,
                                                 "output": ["private-value"]})

    async def recv(self):
        if self.mode == "stalled" and not self.inbox:
            raise TimeoutError
        return self.inbox.pop(0)


@pytest.fixture
def session(tmp_path, monkeypatch):
    monkeypatch.setattr(budget, "active", lambda now=None: True)
    monkeypatch.setattr(pilot, "active", lambda: True)
    monkeypatch.setattr(manual, "active", lambda: True)
    monkeypatch.setattr(pilot, "ROOT", tmp_path)
    monkeypatch.setattr(pilot, "settings", lambda: {
        "G1_BOSON_API_KEY": "private-value-b", "G1_DASHSCOPE_API_KEY": "private-value-c",
        "G1_DASHSCOPE_WORKSPACE_ID": "ws-demo",
    })
    case = Stimulus(1, "normal", b"\x00\x10" * (120 * 16) + bytes(800 * MS))
    monkeypatch.setattr(manual, "verified_samples", lambda: [case])
    monkeypatch.setattr(manual, "StreamPlayer", Player)
    return case


@pytest.mark.parametrize("route", ["B", "C"])
def test_manual_single_submission(session, monkeypatch, route):
    connection = Connection(route, "ok")
    calls = []

    def connect(endpoint, **opts):
        assert endpoint.startswith("wss://api.boson.ai/" if route == "B"
                                   else "wss://ws-demo.cn-beijing.maas.aliyuncs.com/")
        assert opts["additional_headers"]["Authorization"] == "Bearer private-value-" + route.lower()
        assert opts["proxy"] is None
        calls.append(endpoint)
        return connection

    monkeypatch.setattr(manual, "DirectSocket", connect)
    assert pilot.run(route=route, rates_verified=True)["attempts"] == 0
    assert not calls
    result = pilot.run(budget.MANUAL, route=route, rates_verified=True)
    assert result["status"] == "ok" and result["usage_checked"]
    assert result["commit_ms"] <= result["rx_ms"] <= result["play_ms"]
    assert "private-value" not in json.dumps(result)
    assert len(calls) == 1
    assert [f["type"] for f in connection.sent] == [
        "session.update", "input_audio_buffer.append", "input_audio_buffer.append",
        "input_audio_buffer.commit", "response.create"]
    assert b"".join(base64.b64decode(f["audio"]) for f in connection.sent if "audio" in f) == (
        session.pcm[:session.end_ms * MS])
    assert pilot.run(budget.MANUAL, route=route, rates_verified=True)["attempts"] == 0
    assert len(calls) == 1


@pytest.mark.parametrize("mode", ["auto", "bad_rate", "extra", "missing", "long", "refused",
                                  "unknown_model", "no_limit"])
def test_unverified_or_missing_result_blocks_next_turn(session, monkeypatch, mode):
    connection = Connection("B", mode)
    monkeypatch.setattr(manual, "DirectSocket", lambda *a, **k: connection)
    result = pilot.run(budget.MANUAL, route="B")
    assert result["attempts"] == 1 and result["next_sample"] is None
    assert result.get("usage_checked") is not True
    assert "private-value" not in json.dumps(result)
    assert pilot.run(budget.MANUAL, route="B", sample_number=2)["attempts"] == 0
    if mode in {"auto", "bad_rate", "refused", "unknown_model", "no_limit"}:
        assert len(connection.sent) == 1
    if mode == "refused":
        assert result["provider_code"] == "InvalidApiKey"
    if mode == "long":
        assert result["status"] == "audio_limit"


def test_timeout_after_audio_keeps_partial_metrics_separate(session, monkeypatch):
    monkeypatch.setattr(manual, "compare_active", lambda: True)
    connection = Connection("B", "stalled")
    monkeypatch.setattr(manual, "DirectSocket", lambda *a, **kw: connection)
    report = {"approval": budget.COMPARE, "mode": "bounded"}
    with pytest.raises(TimeoutError):
        asyncio.run(manual.measure("B", session, pilot.settings(), Player(), report))
    assert report["phase"] == "audio_output" and report["audio_chunks"] == 1
    assert report["partial_output_ms"] == 20 and report["last_audio_ms"] >= report["rx_ms"]
    assert "partial_first_voice_ms" in report and "partial_startup_wait_ms" in report
    assert "first_voice_ms" not in report and "usage" not in report
    assert "private-value" not in json.dumps(report)


def test_manual_never_uses_other_approval_or_starts_without_rates(session):
    with pytest.raises(ValueError):
        pilot.run(budget.APPROVAL, route="B")
    with pytest.raises(ValueError):
        pilot.run(budget.MANUAL, route="A")
    assert pilot.run(budget.MANUAL, route="C")["attempts"] == 0


def test_expiry_precedes_reads_and_output(monkeypatch):
    monkeypatch.setattr(pilot, "active", lambda: False)
    monkeypatch.setattr(manual, "active", lambda: False)
    monkeypatch.setattr(pilot, "settings", lambda: pytest.fail("credentials read"))
    assert pilot.run(budget.MANUAL, route="C", rates_verified=True)["attempts"] == 0


def test_stream_clock_skips_silence_and_never_reads_input():
    player = StreamPlayer()
    timing = SimpleNamespace(currentTime=1.0, outputBufferDacTime=1.1)
    output = bytearray(480)
    status = SimpleNamespace(output_underflow=False)
    player.feed(bytes(480) + b"\x00\x10" * 240)
    player._render(output, 240, timing, status)
    assert not any(output) and player.first_voice is None
    player._render(output, 240, timing, status)
    assert any(output) and player.first_voice >= player.first_write + 0.099
    player._render(output, 240, timing, status)
    assert not any(output) and player.starved == 240
    with pytest.raises(ValueError):
        player.feed(bytes(576000))


def test_configuration_only_hold_retained_and_c_matches_first_b_with_audio(tmp_path):
    ledger = budget.Ledger(tmp_path / "isolated.sqlite")
    ledger.reserve("B", 1, budget.START, approval=budget.MANUAL)
    before_audio = {"route": "B", "approval": budget.MANUAL, "sample": 1,
                    "last_event": "session.created", "phase": "verify_manual_mode", "status": "protocol"}
    for invalid in [{"requested": True}, {"input_ms": 100}, {"route": "C"}, {"phase": "response"}]:
        with pytest.raises(ValueError):
            ledger.acknowledge_unsent(before_audio | invalid)
    ledger.acknowledge_unsent(before_audio)
    ledger.reserve("B", 2, budget.START, approval=budget.MANUAL)
    ledger.check_usage("B", 2, 300, 45)
    assert ledger.next_manual("C") == 2
    ledger.reserve("C", 2, budget.START, approval=budget.MANUAL)
    assert ledger.next_manual("C") is None
    assert ledger.pending("B") == (None, "USD", 50000)
    assert ledger.pending("C") == (2, "CNY", 2270000)
