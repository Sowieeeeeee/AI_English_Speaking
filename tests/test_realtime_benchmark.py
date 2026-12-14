import json
import subprocess
import sys
from collections import Counter

import pytest
from pydantic import ValidationError

from experiments.realtime.measure import Budget, Trial, summarize
from experiments.realtime.samples import samples, simulate
from tests.helpers import post_start_session


@pytest.mark.parametrize("query,enabled", [("", False), ("?benchmark=0", False), ("?benchmark=1", True)])
def test_baseline_wire_format(client, query, enabled):
    session = post_start_session(client, "ordering", mode="realtime").json()["session_id"]
    with client.websocket_connect(f"/api/realtime/{session}{query}") as ws:
        assert ws.receive_json()["event"] == "ready"
        for frame in samples(10)[0].pcm():
            ws.send_bytes(frame)
        ws.send_json({"type": "commit"})
        events = [ws.receive_json() for _ in range(5)]
    assert [e["event"] for e in events] == [
        "turn_started", "transcription_final", "reply_text", "reply_audio", "turn_complete"
    ]
    audio = events[3]
    assert all(e["generation"] == 1 for e in events)
    assert ("timings_ms" in audio) == enabled
    if enabled:
        assert set(audio["timings_ms"]) == {"asr_ms", "llm_ms", "tts_ms"}
        assert all(v >= 0 for v in audio["timings_ms"].values())
    assert audio["mock"]


def trial(**kwargs):
    default = dict(route="A", source="synthetic", sample=1, kind="normal", status="ok",
                   end_ms=200, commit_ms=300, rx_ms=500, play_ms=530)
    return Trial(**(default | kwargs))


def test_nearest_rank_and_failure_denominator():
    rows = [trial(sample=i, play_ms=500 + i, asr_ms=10) for i in range(20, 0, -1)]
    rows.extend([trial(sample=21, status="timeout", play_ms=None),
                 trial(sample=22, status="cancelled", play_ms=None)])
    result = summarize(rows)
    assert result["first_audio"] == {"n": 20, "p50_ms": 310, "p95_ms": 319}
    assert result["failure_rate"] == 2 / 22
    assert result["failures"] == {"timeout": 1, "cancelled": 1}
    assert result["stages"]["tts_ms"]["p50_ms"] is None
    assert result["stages"]["asr_ms"]["n"] == 20


@pytest.mark.parametrize("fields", [
    {"transcript": "private"}, {"sample": True}, {"play_ms": 10200}, {"rx_ms": 200},
    {"rx_ms": None}, {"play_ms": 499}, {"kind": "pause"}, {"kind": "backchannel"},
    {"kind": "interrupt", "interrupt_ms": 300, "stopped_ms": 299}, {"asr_ms": float("nan")},
])
def test_invalid_data_rejected(fields):
    with pytest.raises(ValidationError):
        trial(**fields)


@pytest.mark.parametrize("rows", [
    [], [trial(), trial()], [trial(), trial(sample=2, source="acoustic")],
    [trial(), trial(sample=2, route="C")],
])
def test_no_duplicate_or_mixed_results(rows):
    with pytest.raises(ValueError):
        summarize(rows)


def test_matrix_and_replay():
    assert samples(100)[:10] == samples(10)
    assert Counter(s.kind for s in samples(100)) == {
        "normal": 50, "pause": 20, "interrupt": 20, "backchannel": 10,
    }
    assert all(len(chunk) == 640 for chunk in samples(10)[0].pcm())
    assert [sum(not any(f) for f in s.pcm()) for s in samples(10)[5:7]] == [20, 45]
    rows = simulate(10, Budget(10, 10))
    result = summarize(rows)
    assert result["stop"] == {"n": 2, "p50_ms": 40, "p95_ms": 40}
    assert result["first_audio"]["n"] == 7
    assert result["early_reply"] == {"observed": 2, "count": 1}
    assert result["false_stop"] == {"observed": 1, "count": 0}


def test_budget_stops_before_next_dispatch():
    cap = Budget(3, 7)
    assert cap.reserve(5)
    assert not cap.reserve(3)
    assert cap == Budget(2, 2)
    assert len(simulate(10, cap)) == 2
    assert not Budget(0, 100).reserve(1)
    assert not Budget(10, 0).reserve(1)
    with pytest.raises(ValueError):
        cap.reserve(-1)
    with pytest.raises(ValueError):
        Budget(2, float("inf"))


def test_cli_roundtrip_and_closed_errors():
    cli = [sys.executable, "-m", "experiments.realtime"]
    raw = subprocess.check_output([*cli, "--raw", "--simulate", "100", "--units", "8"])
    assert len(json.loads(raw)) == 8
    result = json.loads(subprocess.check_output([*cli, "--recompute"], input=raw))
    assert result == summarize(simulate(100, Budget(8, 8)))
    bad = subprocess.run([*cli, "--recompute"], input=b'[{"text":"private-words"}]', capture_output=True)
    assert bad.returncode and b"private-words" not in bad.stderr + bad.stdout
