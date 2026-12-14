"""Streaming playback timestamps. Never open or enumerate an input device."""

import asyncio
import time

from .pilot_a import _audible_offset


class StreamPlayer:
    def __init__(self):
        self.audio = bytearray()
        self.position = 0
        self.first_write = self.first_voice = None
        self.last_output = 0
        self.underflows = 0
        self.starved = 0
        self.finished = False
        self.output_blocks = []

    def __enter__(self):
        import sounddevice

        self.stream = sounddevice.RawOutputStream(
            samplerate=24000, channels=1, dtype="int16", blocksize=240,
            latency="low", callback=self._render,
        )
        try:
            self.stream.start()
        except Exception:
            self.stream.close()
            raise
        return self

    def __exit__(self, *exc):
        try:
            self.stream.abort()
        finally:
            self.stream.close()

    def feed(self, pcm):
        if self.finished or len(self.audio) + len(pcm) > 576000 or len(pcm) % 2:
            raise ValueError("unexpected audio")
        self.audio.extend(pcm)

    def _render(self, output, frames, timing, status):
        now = time.perf_counter()
        output[:] = bytes(frames * 2)
        available = len(self.audio) - self.position
        size = min(frames * 2, available)
        if self.first_write and status.output_underflow:
            self.underflows += 1
        if size < frames * 2 and not self.finished:
            if self.first_write:
                self.starved += frames
            return
        if not size:
            return
        block = bytes(self.audio[self.position:self.position + size])
        output[:size] = block
        self.position += size
        self.first_write = self.first_write or now
        dac = now + max(0, timing.outputBufferDacTime - timing.currentTime)
        self.last_output = dac + size / 48000
        self.output_blocks.append((dac, self.position // 2, size // 2))
        if self.first_voice is None:
            offset = _audible_offset(block.ljust(480, b"\x00"))
            if offset is not None:
                self.first_voice = dac + offset / 1000

    async def drain(self):
        self.finished = True
        async with asyncio.timeout(14):
            while self.position < len(self.audio) or time.perf_counter() < self.last_output:
                await asyncio.sleep(0.01)

    def played_at(self, now):
        """Count audio samples scheduled before now, ignoring gaps filled with silence."""
        for start, end, size in reversed(self.output_blocks):
            if start <= now:
                return end - size + min(size, int((now - start) * 24000))
        return 0

    def halt(self):
        self.stream.abort()
        return time.perf_counter()
