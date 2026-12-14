"""Synthetic markers only. No speech corpus, devices or provider calls."""

from dataclasses import dataclass
from random import Random

from .measure import Budget, Trial

SEED = 20261214
KINDS = ("normal",) * 5 + ("pause",) * 2 + ("interrupt",) * 2 + ("backchannel",)


@dataclass(frozen=True)
class Sample:
    number: int
    kind: str
    frames: int
    gap_frames: int = 0

    def pcm(self):
        """Yield 20 ms mono PCM16LE at 16 kHz, with a marked mid-turn silence."""
        tone = (b"\x00\x10" * 20 + b"\x00\xf0" * 20) * 8
        for frame in range(self.frames):
            if frame == self.frames // 2:
                for _ in range(self.gap_frames):
                    yield bytes(640)
            yield tone


def samples(size: int) -> list[Sample]:
    if size not in (10, 100):
        raise ValueError("expected a 10 or 100 trial matrix")
    rng = Random(SEED)
    result = []
    for i, kind in enumerate(KINDS * (size // 10), 1):
        frames = 8 if kind == "backchannel" else rng.randint(25, 70)
        gap = {6: 20, 7: 45}.get(i % 10, 0)
        result.append(Sample(i, kind, frames, gap))
    return result


def simulate(size: int, budget: Budget) -> list[Trial]:
    """Feed fixed times to the report code. Times are fixtures, never model results."""
    trials = []
    for sample in samples(size):
        if not budget.reserve(1):
            break
        end = sum(len(frame) for frame in sample.pcm()) / 32
        fields = {}
        if sample.kind == "interrupt":
            fields.update(interrupt_ms=0, stopped_ms=40)
        elif sample.kind == "backchannel":
            fields.update(false_stop=False)
        else:
            sent = end + 700
            received = sent + 200 + 10 * (sample.number % 5)
            fields.update(commit_ms=sent, rx_ms=received, play_ms=received + 20)
            if sample.kind == "pause":
                fields.update(premature=sample.gap_frames * 20 > 700)
        trials.append(Trial(
            route="A", source="synthetic", sample=sample.number,
            kind=sample.kind, end_ms=end, status="ok", **fields,
        ))
    return trials
