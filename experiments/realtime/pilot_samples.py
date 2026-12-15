"""G1-01 fixed fictional utterances. Never open an audio file or a microphone."""

import base64
import hashlib
import json
import shutil
import struct
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

VOICE = "Microsoft Zira Desktop"
PROMPT = "You are an English practice partner. Ask one short follow-up question in English."
# All markers are at 16 kHz mono PCM16 sample boundaries. The 20 ms analysis
# frame is shared by the programmed pauses and the client VAD replay.
FRAME = 640
MS = 32
PHRASES = (
    ("My name is Sam and I started learning English last year.",),
    ("Could I have a bowl of tomato soup without cream, please?",),
    ("Can we move our meeting from Monday to Wednesday afternoon?",),
    ("When you say a short report, do you mean one page or two?",),
    ("I reduced the loading time by caching the most recent results.",),
    ("The part I enjoy most", "is working with a small team."),
    ("I would like to know", "whether the hotel has a quiet room."),
    ("Please help me plan a short trip to the coast.", "Wait, I meant the mountains."),
    ("What should I pack for a weekend in the city?", "Sorry, let me finish."),
    ("Can you tell me about a simple lunch I can make at home?", "Uh-huh."),
)


def synthesize_phrases(words: list[str], *, rate=0) -> list[bytes]:
    script = Path(__file__).with_name("synthesize.ps1")
    shell = shutil.which("pwsh.exe")
    if not shell:
        raise RuntimeError("PowerShell 7 is required for the local Windows voice")
    proc = subprocess.run(
        [str(shell), "-NoProfile", "-NonInteractive", "-File", str(script), "-Rate", str(rate)],
        input=json.dumps(words).encode("ascii"), capture_output=True, timeout=60,
    )
    if proc.returncode or len(proc.stdout.splitlines()) != len(words):
        raise RuntimeError("local English synthesis unavailable")
    return [base64.b64decode(line, validate=True) for line in proc.stdout.splitlines()]


def synthesize() -> list[bytes]:
    return synthesize_phrases([part for case in PHRASES for part in case])


def voiced(frame: bytes) -> bool:
    samples = struct.unpack("<320h", frame)
    return sum(x * x for x in samples) > len(samples) * (32768 * 0.016) ** 2


def trim(pcm: bytes) -> bytes:
    if len(pcm) % 2 or len(pcm) > 12_000 * MS:
        raise ValueError("invalid local speech")
    data = pcm + bytes(-len(pcm) % FRAME)
    offsets = [i for i in range(0, len(data), FRAME) if voiced(data[i:i + FRAME])]
    if not offsets:
        raise ValueError("empty local speech")
    return data[offsets[0]:offsets[-1] + FRAME]


@dataclass(frozen=True)
class Stimulus:
    number: int
    kind: str
    pcm: bytes = field(repr=False)
    gap_start_ms: int | None = None
    gap_ms: int = 0
    intervention: bytes = field(default=b"", repr=False)
    offset_from_play_ms: int | None = None

    @property
    def end_ms(self):
        return len(self.pcm) // MS - 800

    @property
    def input_ms(self):
        return (len(self.pcm) + len(self.intervention)) // MS

    def markers(self):
        return {
            "sample": self.number, "kind": self.kind,
            "input_ms": self.input_ms, "end_ms": self.end_ms,
            "gap_start_ms": self.gap_start_ms, "gap_ms": self.gap_ms,
            "offset_from_play_ms": self.offset_from_play_ms,
            "intervention_ms": len(self.intervention) // MS,
            "sha256": hashlib.sha256(self.pcm).hexdigest(),
            "intervention_sha256": (
                hashlib.sha256(self.intervention).hexdigest() if self.intervention else None
            ),
        }


def compose(parts: list[bytes]) -> list[Stimulus]:
    if len(parts) != sum(map(len, PHRASES)):
        raise ValueError("incomplete utterance set")
    fragments = iter(map(trim, parts))
    result = []
    for i in range(1, 11):
        pcm = bytes(120 * MS) + next(fragments)
        gap, start, extra, offset = 0, None, b"", None
        if i <= 5:
            kind = "normal"
        elif i <= 7:
            kind = "pause"
            gap = 400 if i == 6 else 900
            start = len(pcm) // MS
            pcm += bytes(gap * MS) + next(fragments)
        else:
            kind = "interrupt" if i < 10 else "backchannel"
            offset = {8: 300, 9: 750, 10: 300}[i]
            extra = next(fragments)
        row = Stimulus(i, kind, pcm + bytes(800 * MS), start, gap, extra, offset)
        if row.input_ms > 12_000:
            raise ValueError("input over pilot limit")
        result.append(row)
    return result


def generate():
    return compose(synthesize())


def baseline_commit_ms(case: Stimulus) -> int:
    """Replay the Web threshold on the pilot's exact 20 ms frame grid."""
    start = silence = None
    for i in range(0, len(case.pcm), FRAME):
        now = i // MS
        if voiced(case.pcm[i:i + FRAME]):
            if start is None:
                start = now
            silence = None
        elif start is not None:
            if silence is None:
                silence = now
            if now - silence >= 700 and silence - start >= 300:
                return now
    raise ValueError("no baseline commit")


def verified_samples():
    rows = generate()
    frozen = json.loads(Path(__file__).with_name("pilot-v1.json").read_text("utf8"))
    if [case.markers() for case in rows] != frozen:
        raise ValueError("pilot sample fingerprint changed")
    return rows


if __name__ == "__main__":
    print(json.dumps([case.markers() for case in generate()], indent=2))
