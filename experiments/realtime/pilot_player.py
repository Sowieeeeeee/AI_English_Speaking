"""Streaming playback timestamps. Never open or enumerate an input device."""

import asyncio
import time
from array import array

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
        self.gain = 1.0
        self.change = None
        self.gain_times = {}
        self.buffer_ms = 0
        self.wait_limit_ms = None
        self.first_feed = None
        self.buffer_release = None
        self.resume_origin = None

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
        if pcm and self.first_feed is None:
            self.first_feed = time.perf_counter()
        self.audio.extend(pcm)

    def set_gain(self, action, origin):
        self.change = (action, origin)

    def pause_at_cursor(self, now):
        stopped = self.halt()
        self.position = self.played_at(now) * 2
        self.output_blocks.clear()
        self.last_output = 0
        return stopped

    def resume(self, origin):
        self.resume_origin = origin
        self.stream.start()

    def _apply_gain(self, block, dac):
        change = self.change
        if not change and self.gain == 1.0:
            return block
        samples = array("h", block)
        target = self.gain
        if change:
            self.change = None
            action, origin = change
            target = 0.125 if action == "duck" else 1.0
            self.gain_times[action + "_ms"] = round((dac - origin) * 1000, 2)
        step = (target - self.gain) / len(samples)
        for i, sample in enumerate(samples):
            samples[i] = round(sample * (self.gain + step * (i + 1)))
        self.gain = target
        return samples.tobytes()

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
        if self.first_write is None and self.buffer_ms:
            if available >= self.buffer_ms * 48:
                self.buffer_release = "filled"
            elif self.finished:
                self.buffer_release = "finished"
            elif self.wait_limit_ms is not None and now >= self.first_feed + self.wait_limit_ms / 1000:
                self.buffer_release = "deadline"
            else:
                return
        block = bytes(self.audio[self.position:self.position + size])
        dac = now + max(0, timing.outputBufferDacTime - timing.currentTime)
        output[:size] = self._apply_gain(block, dac)
        self.position += size
        self.first_write = self.first_write or now
        self.last_output = dac + size / 48000
        self.output_blocks.append((dac, self.position // 2, size // 2))
        if self.resume_origin is not None:
            self.gain_times["resume_ms"] = round((dac - self.resume_origin) * 1000, 2)
            self.resume_origin = None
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
