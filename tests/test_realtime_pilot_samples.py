import json
from collections import Counter
from pathlib import Path

import pytest

from experiments.realtime import pilot_samples as s


def test_marker_contract_and_programmed_pauses():
    cases = s.compose([b"\x00\x10" * 8000] * 15)
    assert Counter(c.kind for c in cases) == {
        "normal": 5, "pause": 2, "interrupt": 2, "backchannel": 1,
    }
    for case in cases:
        commit = s.baseline_commit_ms(case)
        if case.number == 7:
            assert commit == case.gap_start_ms + 700 < case.end_ms
        else:
            assert commit == case.end_ms + 700
        assert 0 < case.input_ms <= 12000
        assert len(case.markers()["sha256"]) == 64
        assert "pcm" not in repr(case)
    assert cases[5].gap_ms == 400 and cases[6].gap_ms == 900
    assert [c.offset_from_play_ms for c in cases[7:]] == [300, 750, 300]


def test_frozen_fingerprints_and_empty_or_changed_audio(monkeypatch):
    rows = json.loads(Path(s.__file__).with_name("pilot-v1.json").read_text("utf8"))
    assert [r["sample"] for r in rows] == list(range(1, 11))
    assert len({r["sha256"] for r in rows}) == 10
    with pytest.raises(ValueError):
        s.trim(bytes(640))
    with pytest.raises(ValueError):
        s.compose([b"\x00\x10" * 176000] * 15)
    monkeypatch.setattr(s, "generate", lambda: s.compose([b"\x00\x10" * 8000] * 15))
    with pytest.raises(ValueError, match="fingerprint"):
        s.verified_samples()
