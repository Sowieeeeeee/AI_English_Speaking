"""Offline event handling for one PCM stream. A test supplies the message sink."""

import base64
from collections.abc import Callable
from dataclasses import dataclass, field
from math import isfinite


@dataclass
class Playback:
    response_id: str
    item_id: str | None = None
    content_index: int = 0
    rx_ms: float | None = None
    audio: bytearray = field(default_factory=bytearray, repr=False)
    played_samples: int = 0
    generating: bool = True

    def played(self, samples: int) -> None:
        """Confirm a cumulative count of audible samples, never bytes sent to a device."""
        if type(samples) is not int or not self.played_samples <= samples <= len(self.audio) // 2:
            raise ValueError("invalid playback cursor")
        self.played_samples = samples


class RealtimeSession:
    """Feed decoded frames with their connection number and local monotonic time."""

    audio_event: str
    ready_event: str
    close_codes: dict[int, str] = {}
    auth_errors = {"invalid_api_key", "token_expired", "authentication_error", "401", "403"}
    quota_errors = {"insufficient_quota", "rate_limit_exceeded", "rate_limit_error", "429"}
    output_rate = 24_000

    def __init__(self, send: Callable[[dict], None], *, manual=False, transcribe=False):
        self.send = send
        self.manual = manual
        self.transcribe = transcribe
        self.epoch = 0
        self.state = "closed"
        self.playback: Playback | None = None

    def configuration(self) -> dict:
        raise NotImplementedError

    def connect(self) -> int:
        self._drop_playback()
        self.epoch += 1
        self.seen: set[str] = set()
        self.responses: set[str] = set()
        self.retired_inputs: set[str] = set()
        self.transcripts: set[str] = set()
        self.input_id = None
        self.buffered = False
        self.awaiting = False
        self.partial_playback = False
        self.state = "opening"
        if self.ready_event == "session.created":
            self._configure()
        return self.epoch

    def _configure(self):
        self.state = "configuring"
        self.send({"type": "session.update", "session": self.configuration()})

    def append(self, pcm: bytes):
        if self.state != "ready":
            raise RuntimeError("session is not ready")
        if not pcm or len(pcm) % 2 or len(pcm) > 32_000:
            raise ValueError("expected at most one second of 16 kHz mono PCM16")
        self.send({"type": "input_audio_buffer.append", "audio": base64.b64encode(pcm).decode("ascii")})
        self.buffered = True

    def commit(self):
        if self.state != "ready" or not self.manual or not self.buffered or self.awaiting:
            raise RuntimeError("manual commit unavailable")
        if self.playback and self.playback.generating:
            raise RuntimeError("cancel the active response first")
        self.buffered = False
        self.awaiting = True
        self.send({"type": "input_audio_buffer.commit"})
        self.send({"type": "response.create"})

    def _drop_playback(self):
        if self.playback:
            self.playback.audio.clear()
            self.playback = None

    def interrupt(self, *, automatic=False):
        if self.state != "ready":
            return None
        current = self.playback
        waiting = self.awaiting
        self.awaiting = False
        if waiting and not automatic:
            self.send({"type": "response.cancel"})
        if current is None:
            return "cancelled" if waiting else None
        partial = current.played_samples * 2 < len(current.audio)
        self.partial_playback = partial or current.generating
        self._drop_playback()
        if current.generating and not automatic:
            self.send({"type": "response.cancel"})
        if current.item_id and (partial or current.generating):
            self._truncate(current)
        return "cancelled"

    def _truncate(self, current: Playback):
        """Only protocols with an explicit history correction implement this."""

    def _fail(self, reason: str):
        self._drop_playback()
        self.awaiting = False
        self.state = "closed"
        return reason

    def rejected(self, epoch: int, http_status: int):
        if epoch != self.epoch or self.state not in {"opening", "configuring"}:
            return None
        if http_status in {401, 403}:
            return self._fail("auth")
        return self._fail("quota" if http_status == 429 else "error")

    def close(self, epoch: int, code: int):
        if epoch != self.epoch or self.state == "closed":
            return None
        return self._fail(self.close_codes.get(code, "disconnected"))

    def receive(self, epoch: int, event: dict, at_ms: float) -> str | None:
        if epoch != self.epoch or self.state == "closed":
            return None
        try:
            kind = event["type"]
            key = event["event_id"]
            if not isinstance(kind, str) or not isinstance(key, str) or not key:
                raise ValueError
            if key in self.seen:
                return None
            self.seen.add(key)
            if kind == "error":
                error = event["error"]
                labels = {str(error.get(k, "")).lower() for k in ("type", "code")}
                if labels & self.auth_errors:
                    return self._fail("auth")
                if labels & self.quota_errors:
                    return self._fail("quota")
                return self._fail("error")
            if kind in {"session.idle_timeout", "session.max_duration_reached"}:
                return self._fail("disconnected")
            if self.state == "opening" and kind == "session.created":
                self._configure()
                return None
            if self.state == "configuring" and kind == self.ready_event:
                self.state = "ready"
                return "ready"
            if self.state != "ready":
                return None
            return self._turn(kind, event, at_ms)
        except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
            return self._fail("protocol")

    def _turn(self, kind: str, event: dict, at_ms: float):
        if kind in {"input_audio_buffer.speech_started", "input_audio_buffer.committed",
                    "input_audio_buffer.speech_stopped"}:
            item = self._identifier(event["item_id"])
            if item in self.retired_inputs:
                return None
            if self.input_id and self.input_id != item:
                self.retired_inputs.add(self.input_id)
            self.input_id = item
            if kind == "input_audio_buffer.speech_started":
                return self.interrupt(automatic=True)
            if not self.manual:
                self.awaiting = True
            return None
        if kind in {"conversation.item.input_audio_transcription.completed",
                    "conversation.item.input_audio_transcription.failed"}:
            item = self._identifier(event["item_id"])
            if not self.transcribe or item != self.input_id or item in self.transcripts:
                return None
            self.transcripts.add(item)
            if kind.endswith(".failed"):
                return "transcript_error"
            return "transcript" if event["transcript"].strip() else "empty_transcript"
        if kind == "response.created":
            rid = self._identifier(event["response"]["id"])
            if rid in self.responses:
                return None
            self.responses.add(rid)
            if not self.awaiting:
                return None
            self.awaiting = False
            self._drop_playback()
            self.partial_playback = False
            self.playback = Playback(rid)
            return "started"
        current = self.playback
        if kind == "response.done":
            response = event["response"]
            rid = self._identifier(response["id"])
            self.responses.add(rid)
            if not current or not current.generating or current.response_id != rid:
                return None
            current.generating = False
            if response["status"] != "completed":
                self._drop_playback()
                return "cancelled" if response["status"] == "cancelled" else "error"
            return "completed" if current.rx_ms is not None else "no_audio"
        if kind != self.audio_event or not current or not current.generating:
            return None
        if event["response_id"] != current.response_id:
            return None
        item = self._identifier(event["item_id"])
        index = event["content_index"]
        if type(index) is not int or index < 0 or not isfinite(at_ms) or at_ms < 0:
            raise ValueError
        if current.item_id and (item, index) != (current.item_id, current.content_index):
            raise ValueError
        pcm = base64.b64decode(event["delta"], validate=True)
        if not pcm or len(pcm) % 2:
            raise ValueError
        current.item_id, current.content_index = item, index
        current.audio.extend(pcm)
        if current.rx_ms is None:
            current.rx_ms = at_ms
        return "audio"

    @staticmethod
    def _identifier(value):
        if not isinstance(value, str) or not value:
            raise ValueError
        return value
