"""Offline only. Unseen sentence lengths, pause lengths and Windows voice rates."""

import json

from .local_turn import chunks_until_end
from .pilot_samples import MS, synthesize_phrases, trim

PREFIXES = (
    "Do you know",
    "My colleague would like to find out",
    "Before we decide on a new date for the workshop we need to know",
)
SUFFIX = "if the main hall is available on Friday."


def probe():
    for rate in (-2, 0, 2):
        *starts, tail = map(trim, synthesize_phrases([*PREFIXES, SUFFIX], rate=rate))
        for i, start in enumerate(starts, 1):
            for gap in (400, 900):
                pcm = bytes(120 * MS) + start + bytes(gap * MS) + tail
                end_ms = len(pcm) // MS
                offsets = {}
                for wait in (400, 600, 1000):
                    sent = sum(map(len, chunks_until_end(pcm, long_silence_ms=wait))) // MS
                    offsets[str(wait)] = sent - end_ms
                yield {"prefix": i, "rate": rate, "prefix_ms": len(start) // MS, "gap_ms": gap,
                       "end_ms": end_ms, "offset_by_wait_ms": offsets}


if __name__ == "__main__":
    print(json.dumps(list(probe()), indent=2))
