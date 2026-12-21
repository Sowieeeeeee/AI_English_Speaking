"""Offline speaking coach experiment. In-memory events, mock feedback and SQLite only."""

import asyncio
import base64
import json
import re
import sqlite3
from dataclasses import dataclass

from .higgs import HiggsSession
from .qwen import QwenSession

COMMITTED = "input_audio_buffer.committed"
FINAL = "conversation.item.input_audio_transcription.completed"
FAILED = "conversation.item.input_audio_transcription.failed"


class TurnBoundary:
    """Consume one 20 ms speech flag at a time. 'prepare' has no network side effect."""

    def __init__(self, *, push_to_talk=False):
        self.push_to_talk = push_to_talk
        self.now_ms = self.last_voice_ms = 0
        self.fast = self.prepared = self.committed = False

    def hint(self, speech_end_ms, *, complete):
        # A delayed hint for a previous pause must not shorten the next pause.
        if not self.committed and speech_end_ms and speech_end_ms == self.last_voice_ms:
            self.fast = complete is True

    def release(self):
        if self.push_to_talk and self.last_voice_ms and not self.committed:
            self.committed = True
            return "commit"

    def frame(self, speaking):
        if self.committed:
            return
        self.now_ms += 20
        if speaking:
            cancel = self.prepared
            self.last_voice_ms = self.now_ms
            self.fast = self.prepared = False
            return "cancel_prepare" if cancel else None
        if self.push_to_talk or not self.last_voice_ms:
            return
        quiet = self.now_ms - self.last_voice_ms
        if quiet >= (400 if self.fast else 1000):
            self.committed = True
            return "commit"
        if quiet >= 300 and not self.prepared:
            self.prepared = True
            return "prepare"


@dataclass(frozen=True)
class Suggestion:
    start: int
    quote: str
    replacement: str
    skill: str

    def grounded(self, text):
        return (type(self.start) is int and self.start >= 0
                and all(isinstance(s, str) and s.strip() for s in (self.quote, self.replacement, self.skill))
                and self.quote != self.replacement
                and text.startswith(self.quote, self.start))


class OfflineCoach:
    """One practice session. The media handler never awaits the reviewer."""

    def __init__(self, review, *, timeout=1.0, capacity=8):
        if capacity < 1 or timeout <= 0:
            raise ValueError("a bounded queue and a positive timeout are required")
        self.review, self.timeout = review, timeout
        self.jobs = asyncio.Queue(maxsize=capacity)
        self.epoch = 0
        self.states = {}
        self.db = sqlite3.connect(":memory:", isolation_level=None)
        self.db.execute("PRAGMA temp_store=MEMORY")
        self.db.execute("""CREATE TABLE feedback (
            epoch INTEGER, item TEXT, transcript TEXT, start INTEGER, quote TEXT,
            replacement TEXT, skill TEXT, confirmed INTEGER DEFAULT 0, PRIMARY KEY(epoch,item))""")

    async def __aenter__(self):
        self.worker = asyncio.create_task(self._work())
        return self

    async def __aexit__(self, *exc):
        self.worker.cancel()
        try:
            await self.worker
        except asyncio.CancelledError:
            pass
        finally:
            self.db.close()

    def connect(self):
        for key, state in self.states.items():
            if state == "waiting":
                self.states[key] = "missing"
        self.epoch += 1
        return self.epoch

    def observe(self, epoch, event):
        """Observe only authenticated input events for this connection, alongside playback."""
        item = event.get("item_id")
        if not self.epoch or epoch != self.epoch or not isinstance(item, str) or not item:
            return
        key = (epoch, item)
        kind = event.get("type")
        if kind == COMMITTED:
            self.states.setdefault(key, "waiting")
            return
        if self.states.get(key) != "waiting" or kind not in (FINAL, FAILED):
            return
        text = event.get("transcript")
        if kind == FAILED or not isinstance(text, str) or not text.strip():
            self.states[key] = "unavailable"
            return
        try:
            self.jobs.put_nowait((key, text))
            self.states[key] = "queued"
        except asyncio.QueueFull:
            self.states[key] = "skipped_full"

    async def _work(self):
        while True:
            key, text = await self.jobs.get()
            try:
                if self.states[key] != "queued":
                    continue
                async with asyncio.timeout(self.timeout):
                    result = await self.review(text)
                if self.states[key] != "queued":
                    continue
                if result is None:
                    self.states[key] = "no_suggestion"
                elif not isinstance(result, Suggestion) or not result.grounded(text):
                    self.states[key] = "unsupported_quote"
                else:
                    self.db.execute("""INSERT INTO feedback
                        (epoch,item,transcript,start,quote,replacement,skill) VALUES (?,?,?,?,?,?,?)""",
                        (*key, text, result.start, result.quote, result.replacement, result.skill))
                    self.states[key] = "proposed"
            except Exception as exc:
                if self.states[key] == "queued":
                    self.states[key] = "timeout" if isinstance(exc, TimeoutError) else "failed"
            finally:
                self.jobs.task_done()

    def withdraw(self, key):
        """A learner rejects a transcript or replaces a mistaken turn."""
        if key in self.states:
            self.states[key] = "withdrawn"
            self.db.execute("DELETE FROM feedback WHERE epoch=? AND item=?", key)

    def confirm(self, key):
        if self.states.get(key) == "proposed":
            self.db.execute("UPDATE feedback SET confirmed=1 WHERE epoch=? AND item=?", key)
            self.states[key] = "confirmed"

    def practice_topics(self):
        return self.db.execute("""SELECT skill, COUNT(*) FROM feedback WHERE confirmed=1
            GROUP BY skill HAVING COUNT(*) >= 2 ORDER BY COUNT(*) DESC, skill""").fetchall()


async def example_review(text):
    """One deliberately narrow fixture, not a general grammar assessor."""
    match = re.fullmatch(r"Yesterday I (go) to the (park|library)\.", text)
    if match:
        return Suggestion(match.start(1), "go", "went", "simple_past")


def probe_boundaries():
    """Optional Windows voice replay. No labels or future text go into the boundary detector."""
    from .endpoint_probe import PREFIXES, SUFFIX
    from .local_turn import chunks_until_end
    from .pilot_samples import FRAME, MS, synthesize_phrases, trim, voiced

    for rate in (-2, 0, 2):
        *starts, tail = map(trim, synthesize_phrases([*PREFIXES, SUFFIX], rate=rate))
        for index, start in enumerate(starts, 1):
            for gap in (400, 900):
                pcm = bytes(120 * MS) + start + bytes(gap * MS) + tail
                end = len(pcm) // MS
                baseline = sum(map(len, chunks_until_end(pcm))) // MS
                gate = TurnBoundary()
                padded = pcm + bytes(1200 * MS)
                for pos in range(0, len(padded), FRAME):
                    if gate.frame(voiced(padded[pos:pos + FRAME])) == "commit":
                        break
                yield {"rate": rate, "prefix": index, "gap_ms": gap, "baseline_ms": baseline - end,
                       "unknown_ms": gate.now_ms - end if gate.committed else None}


async def demo(provider):
    """Pass mock server messages through an existing protocol adapter and the coach."""
    started, release = asyncio.Event(), asyncio.Event()
    order, sent, audio_sink = [], [], bytearray()

    async def slow_review(text):
        if not started.is_set():
            order.append("review_started")
            started.set()
            await release.wait()
            order.append("review_released")
        return await example_review(text)

    async with OfflineCoach(slow_review) as coach:
        session = provider(sent.append, manual=True, transcribe=True)
        connection = session.connect()
        epoch = coach.connect()
        serial = 0

        def emit(kind, **data):
            nonlocal serial
            serial += 1
            event = {"event_id": str(serial), "type": kind, **data}
            result = session.receive(connection, event, serial * 20)
            if result == "audio":
                audio_sink.extend(base64.b64decode(event["delta"], validate=True))
                order.append("audio_received")
            coach.observe(epoch, event)
            return result

        emit("session.created")
        if session.ready_event == "session.updated":
            emit("session.updated")
        for item in ("first", "second"):
            session.append(b"\x01\x04" * 320)
            session.commit()
            emit(COMMITTED, item_id=item)
            emit("response.created", response={"id": item})
            if item == "second":
                # The first transcript arrives after the next input is committed.
                late = emit(FINAL, item_id="first", transcript="Yesterday I go to the park.")
                await asyncio.wait_for(started.wait(), 1)
            emit(session.audio_event, item_id="out-" + item, content_index=0,
                 response_id=item, delta=base64.b64encode(b"\x01\x04" * 240).decode())
            emit("response.done", response={"id": item, "status": "completed"})
        emit(FINAL, item_id="second", transcript="Yesterday I go to the library.")
        release.set()
        await coach.jobs.join()
        before = coach.practice_topics()
        for item in ("first", "second"):
            coach.confirm((epoch, item))
        return {"provider": session.route, "events": order, "mock_audio_bytes": len(audio_sink),
                "late_transcript_emitted_by_media": late == "transcript",
                "response_requests": sum(frame["type"] == "response.create" for frame in sent),
                "before_confirmation": before, "after_confirmation": coach.practice_topics()}


if __name__ == "__main__":
    print(json.dumps([asyncio.run(demo(provider)) for provider in (HiggsSession, QwenSession)], indent=2))
