"""A closed, content-free interchange format for per-trial monotonic times."""

from collections import Counter
from dataclasses import dataclass
from math import ceil
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Trial(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False, frozen=True)

    route: Literal["A", "B", "C"]
    source: Literal["synthetic", "player_estimate", "acoustic"]
    sample: int = Field(gt=0)
    kind: Literal["normal", "pause", "interrupt", "backchannel"]
    status: Literal["ok", "timeout", "cancelled", "no_audio", "disconnected",
                    "auth", "quota", "protocol", "error", "mock"]
    end_ms: float = Field(ge=0)
    commit_ms: float | None = Field(default=None, ge=0)
    rx_ms: float | None = Field(default=None, ge=0)
    play_ms: float | None = Field(default=None, ge=0)
    interrupt_ms: float | None = Field(default=None, ge=0)
    stopped_ms: float | None = Field(default=None, ge=0)
    premature: bool | None = None
    false_stop: bool | None = None
    asr_ms: float | None = Field(default=None, ge=0)
    llm_ms: float | None = Field(default=None, ge=0)
    tts_ms: float | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def check_times(self):
        if self.commit_ms is not None and self.rx_ms is not None and self.rx_ms < self.commit_ms:
            raise ValueError("audio received before submission")
        if self.play_ms is not None and (self.rx_ms is None or self.play_ms < self.rx_ms):
            raise ValueError("playback without a preceding audio frame")
        if self.status != "ok":
            return self
        if self.kind in {"normal", "pause"}:
            if self.kind == "pause" and self.premature is None:
                raise ValueError("pause trials require an explicit early-reply observation")
            if self.rx_ms is None or self.play_ms is None:
                raise ValueError("successful speech requires ordered receive and play times")
            if self.play_ms < self.end_ms or self.play_ms - self.end_ms >= 10_000:
                raise ValueError("missing on-time reply after the final speech sample")
        if self.kind == "interrupt" and (
            self.interrupt_ms is None or self.stopped_ms is None
            or self.stopped_ms < self.interrupt_ms
        ):
            raise ValueError("missing or invalid interruption interval")
        if self.kind == "backchannel" and self.false_stop is None:
            raise ValueError("backchannel trials require an explicit stop observation")
        return self


def _distribution(values: list[float]) -> dict:
    values.sort()
    if not values:
        return {"n": 0, "p50_ms": None, "p95_ms": None}
    return {
        "n": len(values),
        "p50_ms": round(values[ceil(len(values) * 0.50) - 1], 3),
        "p95_ms": round(values[ceil(len(values) * 0.95) - 1], 3),
    }


def summarize(trials: list[Trial]) -> dict:
    if not trials or len({(t.source, t.route) for t in trials}) != 1:
        raise ValueError("use one non-empty source and route per summary")
    if len({t.sample for t in trials}) != len(trials):
        raise ValueError("duplicate sample number")
    ok = [t for t in trials if t.status == "ok"]
    failures = Counter(t.status for t in trials if t.status != "ok")
    pauses = [t for t in ok if t.kind == "pause"]
    nods = [t for t in ok if t.kind == "backchannel"]
    return {
        "source": trials[0].source, "route": trials[0].route,
        "attempted": len(trials), "successful": len(ok), "failures": dict(failures),
        "failure_rate": (len(trials) - len(ok)) / len(trials),
        "stages": {
            field: _distribution([getattr(t, field) for t in ok if getattr(t, field) is not None])
            for field in ("asr_ms", "llm_ms", "tts_ms")
        },
        "first_audio": _distribution([
            t.play_ms - t.end_ms for t in ok if t.kind in {"normal", "pause"}
        ]),
        "stop": _distribution([
            t.stopped_ms - t.interrupt_ms for t in ok if t.kind == "interrupt"
        ]),
        "early_reply": {"observed": len(pauses), "count": sum(t.premature for t in pauses)},
        "false_stop": {"observed": len(nods), "count": sum(t.false_stop for t in nods)},
    }


@dataclass
class Budget:
    """Reserve the upper bound before dispatch, including unsuccessful attempts."""

    remaining_trials: int
    remaining_units: int

    def __post_init__(self):
        if any(type(n) is not int or n < 0 for n in (self.remaining_trials, self.remaining_units)):
            raise ValueError("budget limits must be non-negative integers")

    def reserve(self, upper_bound: int) -> bool:
        if type(upper_bound) is not int or upper_bound <= 0:
            raise ValueError("supply a positive integer bound")
        if self.remaining_trials < 1 or self.remaining_units < upper_bound:
            return False
        self.remaining_trials -= 1
        self.remaining_units -= upper_bound
        return True
