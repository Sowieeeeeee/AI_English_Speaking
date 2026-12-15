import asyncio
import base64
import io
import json
import sqlite3
import wave
from datetime import timedelta
from types import SimpleNamespace

import httpx
import pytest

from experiments.realtime import endpoint_probe, pilot_budget as budget, pilot_omni as omni, pilot_player, pilot_repeat
from experiments.realtime.pilot_player import StreamPlayer
from experiments.realtime.pilot_samples import MS, PROMPT, Stimulus


def test_comparison_does_not_reopen_older_approvals(tmp_path):
    ledger = budget.Ledger(tmp_path / "ledger.sqlite")
    when = budget.COMPARE_START
    assert not budget.repeat_active(when) and not budget.active(when)
    assert budget.compare_active(when) and budget.compare_active(budget.COMPARE_END - timedelta(seconds=30))
    assert not budget.compare_active(budget.COMPARE_END - timedelta(seconds=29))
    for route, mode, number in [("A", "web", 1), ("B", "semantic", 2), ("D", "coach", 8),
                                ("C", "bounded", 9), ("C", "coach", 2), ("D", "manual", 6)]:
        with pytest.raises(ValueError):
            ledger.reserve_repeat(route, mode, number, when, approval=budget.COMPARE)
    with pytest.raises(ValueError):
        ledger.reserve_repeat("D", "transcript", 2, when)
    n = ledger.reserve_repeat("D", "transcript", 2, when, approval=budget.COMPARE)
    with pytest.raises(ValueError):
        ledger.finish_repeat(n, "ok", {})
    ledger.finish_repeat(n, "timeout", {}, approval=budget.COMPARE)
    with sqlite3.connect(ledger.path) as db:
        assert db.execute("SELECT approval,held,status FROM repeat_attempts").fetchall() == [
            (budget.COMPARE, 1000000, "timeout")]


def test_offline_probe_keeps_the_same_waveform_across_policies(monkeypatch):
    def fake(words, rate):
        assert len(words) == 4 and rate in (-2, 0, 2)
        return [b"\x00\x10" * (16 * ms) for ms in (800, 1600, 2500, 2000)]

    monkeypatch.setattr(endpoint_probe, "synthesize_phrases", fake)
    rows = list(endpoint_probe.probe())
    assert len(rows) == 18
    assert rows[1]["offset_by_wait_ms"] == {"400": 400, "600": 600, "1000": 1000}
    assert rows[4]["offset_by_wait_ms"] == {"400": -2000, "600": 600, "1000": 1000}
    assert rows[5]["offset_by_wait_ms"] == {"400": -2500, "600": -2300, "1000": 1000}


def test_partial_usage_blocks_only_the_same_comparison_route(tmp_path, monkeypatch):
    monkeypatch.setattr(pilot_repeat, "ROOT", tmp_path)
    monkeypatch.setattr(pilot_repeat, "compare_active", lambda: True)
    monkeypatch.setattr(pilot_repeat, "settings", lambda: pytest.fail("read key after missing usage"))
    ledger = budget.Ledger(tmp_path / ".g1-pilot" / "ledger.sqlite")
    assert not ledger.comparison_pending("B")
    when = budget.COMPARE_START
    n = ledger.reserve_repeat("B", "bounded", 2, when, approval=budget.COMPARE)
    assert ledger.comparison_pending("B")
    ledger.finish_repeat(n, "timeout", {}, approval=budget.COMPARE)
    assert pilot_repeat.run_repeat("B", "bounded", 7, live="G1-04")["blockers"] == ["previous_usage_unverified"]
    with pytest.raises(ValueError):
        ledger.reserve_repeat("B", "bounded", 7, when, approval=budget.COMPARE)
    assert not ledger.comparison_pending("C")
    m = ledger.reserve_repeat("C", "bounded", 7, when, approval=budget.COMPARE)
    ledger.finish_repeat(m, "ok", {"input_tokens": 100, "output_tokens": 50}, approval=budget.COMPARE)
    assert not ledger.comparison_pending("C")


def test_only_live_approved_trial_can_touch_input(monkeypatch, tmp_path):
    monkeypatch.setattr(pilot_repeat, "ROOT", tmp_path)
    monkeypatch.setattr(pilot_repeat, "settings", lambda: pytest.fail("read key"))
    monkeypatch.setattr(pilot_repeat, "compare_active", lambda: False)
    assert pilot_repeat.run_repeat("D", "coach", 2, live="G1-04")["blockers"] == ["outside_approval_window"]
    with pytest.raises(ValueError):
        pilot_repeat.run_repeat("D", "coach", 2, live="G1-03")
    monkeypatch.setattr(pilot_repeat, "settings", lambda: {})
    monkeypatch.setattr(pilot_repeat, "compare_active", lambda: True)
    monkeypatch.setattr(pilot_repeat, "verified_samples", lambda: pytest.fail("synthesized"))
    assert pilot_repeat.run_repeat("D", "transcript", 6)["attempts"] == 0
    assert pilot_repeat.run_repeat("D", "transcript", 6, live="G1-04")["blockers"]


@pytest.mark.parametrize("coach", [True, False])
def test_omni_sends_one_wav_no_reference_or_audio_output(coach):
    pcm = b"\x01\x04" * 16000
    data = omni.payload(pcm, coach=coach)
    assert data["model"] == "qwen3.8-omni-flash" and data["modalities"] == ["text"]
    assert data["stream"] is coach and ("stream_options" in data) is coach
    assert data["enable_thinking"] is False and data["max_tokens"] == 96
    prompt, sound = data["messages"][0]["content"]
    assert prompt["text"] == (PROMPT if coach else omni.TRANSCRIBE)
    assert sound["input_audio"]["format"] == "wav"
    with wave.open(io.BytesIO(base64.b64decode(sound["input_audio"]["data"].split(",")[1]))) as f:
        assert f.getparams()[:3] == (1, 2, 16000) and f.readframes(16000) == pcm
    for invalid in (b"", b"a", bytes(12001 * MS)):
        with pytest.raises(ValueError):
            omni.payload(invalid, coach=coach)


def packet(text="Private text?", finish="stop", **changes):
    body = {"model": omni.MODEL, "choices": [{"index": 0, "message": {"content": text},
                                              "finish_reason": finish}],
            "usage": {"prompt_tokens": 62, "completion_tokens": 3}}
    body.update(changes)
    return body


def stream(items, *, done=True):
    content = "".join("data: " + json.dumps(x) + "\n\n" for x in items)
    return httpx.Response(200, text=content + ("data: [DONE]\n\n" if done else ""),
                          headers={"content-type": "text/event-stream; charset=utf-8"})


def delta(text, finish=None):
    return packet(choices=[{"index": 0, "delta": {"content": text}, "finish_reason": finish}], usage=None)


def test_stream_must_include_usage_and_terminate():
    messages = [delta("Private"), delta(" text?", "stop"), packet(choices=[])]
    report = {}
    assert asyncio.run(omni.read_reply(stream(messages), report, 0)) == "Private text?"
    assert report["text_chunks"] == 2 and report["usage"]["input_tokens"] == 62
    assert "Private" not in json.dumps(report)
    for r in (stream(messages, done=False), stream(messages[:-1]), stream(messages + [delta("extra")])):
        with pytest.raises(ValueError):
            asyncio.run(omni.read_reply(r, {}, 0))


def test_http_failure_only_exposes_known_error_code():
    report = {}
    response = httpx.Response(400, json={"error": {"code": "InvalidParameter", "message": "private"}})
    with pytest.raises(ValueError):
        asyncio.run(omni.read_reply(response, report, 0))
    assert report == {"http_status": 400, "provider_code": "InvalidParameter", "status": "rejected"}


@pytest.mark.parametrize("invalid", [packet(finish="length"), packet(model="other"), packet(""),
                                     packet(usage={"prompt_tokens": True, "completion_tokens": 1}),
                                     packet(usage={"prompt_tokens": 29, "completion_tokens": 97})])
def test_refuse_wrong_models_truncated_replies_and_bad_usage(invalid):
    with pytest.raises(ValueError):
        asyncio.run(omni.read_reply(httpx.Response(200, json=invalid), {}, 0))


def test_omni_transcript_one_dispatch_no_content_logged(monkeypatch):
    calls = []
    question = "Could I have a bowl of tomato soup without cream, please?"
    client = httpx.AsyncClient

    def send(request):
        calls.append(request)
        assert request.url.host == "example.cn-beijing.maas.aliyuncs.com"
        assert question.encode() not in request.content
        return httpx.Response(200, json=packet(question))

    monkeypatch.setattr(omni.httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(send), **kw))
    monkeypatch.setattr(omni, "compare_active", lambda: True)
    monkeypatch.setattr(omni, "wait_until", lambda target: asyncio.sleep(0))
    case = Stimulus(2, "normal", b"\x00\x10" * 32000 + bytes(800 * MS))
    report = {"mode": "transcript", "end_ms": case.end_ms}
    values = {"G1_DASHSCOPE_WORKSPACE_ID": "example", "G1_DASHSCOPE_API_KEY": "fake-key"}
    asyncio.run(omni.measure_omni(case, values, None, report))
    assert len(calls) == 1 and report["words_match"] and report["input_ms"] == 2600
    assert report["status"] == "ok" and "first_voice_ms" not in report
    assert question not in json.dumps(report) and "fake-key" not in json.dumps(report)


@pytest.mark.parametrize("tail_ms,delay,release", [(110, 0.01, "filled"), (0, 0.081, "deadline")])
def test_startup_wait_starts_at_first_audio_and_is_never_rearmed(monkeypatch, tail_ms, delay, release):
    clock = SimpleNamespace(now=1.)
    clock.perf_counter = lambda: clock.now
    monkeypatch.setattr(pilot_player, "time", clock)
    p = StreamPlayer()
    p.buffer_ms, p.wait_limit_ms = 120, 80
    output = bytearray(480)
    timing = SimpleNamespace(outputBufferDacTime=1, currentTime=1)
    status = SimpleNamespace(output_underflow=False)
    p.feed(b"")
    clock.now = 2.
    p.feed(b"\x01\x04" * 240)
    p._render(output, 240, timing, status)
    assert p.position == 0
    clock.now += delay
    p.feed(b"\x01\x04" * 24 * tail_ms)
    p._render(output, 240, timing, status)
    assert p.buffer_release == release and p.position == 480
    p.feed(b"\x01\x04" * 240)
    p._render(output, 240, timing, status)
    assert p.position == 960
