import base64
import json

import pytest

from experiments.realtime.higgs import HiggsSession
from experiments.realtime.measure import Trial, summarize
from experiments.realtime.qwen import QwenSession
from experiments.realtime.samples import samples


class Replay:
    """In-memory duplex link. Only JSON-compatible events cross the wire."""

    def __init__(self, provider, **options):
        self.sent = []
        self.client = provider(lambda msg: self.sent.append(json.loads(json.dumps(msg))), **options)
        self.count = 0
        self.epoch = self.client.connect()

    def emit(self, kind, *, now=100, epoch=None, **data):
        self.count += 1
        event = {"event_id": f"e{self.count}", "type": kind, **data}
        return self.client.receive(epoch or self.epoch, json.loads(json.dumps(event)), now)

    def ready(self):
        if isinstance(self.client, QwenSession):
            assert self.emit("session.created") is None
            assert self.emit("session.updated") == "ready"
        else:
            assert self.emit("session.created") == "ready"

    def start(self, label="1"):
        self.emit("input_audio_buffer.speech_started", item_id="user" + label)
        self.emit("input_audio_buffer.speech_stopped", item_id="user" + label)
        assert self.emit("response.created", response={"id": label}) == "started"

    def audio(self, label="1", **data):
        payload = dict(response_id=label, item_id="out" + label, content_index=0,
                       delta=base64.b64encode(b"\x01\x03" * 2400).decode())
        return self.emit(self.client.audio_event, **(payload | data))


@pytest.fixture(params=[HiggsSession, QwenSession])
def provider(request):
    return request.param


def test_higgs_configuration():
    wire = Replay(HiggsSession)
    assert wire.client.endpoint == "wss://api.boson.ai/v1/realtime?model=higgs-realtime-1.5"
    assert len(wire.sent) == 1 and wire.sent[0]["type"] == "session.update"
    config = wire.sent[0]["session"]
    assert config["audio"]["input"] == {
        "format": {"type": "audio/pcm", "rate": 16000}, "turn_detection": {"type": "semantic_vad"}
    }
    assert config["audio"]["output"]["format"] == {"type": "audio/pcm", "rate": 24000}
    assert config["max_output_tokens"] == 512
    manual = Replay(HiggsSession, manual=True, transcribe=True)
    audio_in = manual.sent[0]["session"]["audio"]["input"]
    assert audio_in["turn_detection"] is None
    assert audio_in["transcription"] == {"model": "higgs-stt-3.1"}


def test_manual_audio_and_report(provider):
    wire = Replay(provider, manual=True)
    client = wire.client
    with pytest.raises(RuntimeError):
        client.append(bytes(640))
    wire.ready()
    with pytest.raises(RuntimeError):
        client.commit()
    for chunk in samples(10)[0].pcm():
        client.append(chunk)
        assert wire.sent[-1]["type"] == "input_audio_buffer.append"
        assert base64.b64decode(wire.sent[-1]["audio"]) == chunk
    client.commit()
    assert [e["type"] for e in wire.sent[-2:]] == ["input_audio_buffer.commit", "response.create"]
    wire.emit("input_audio_buffer.committed", item_id="user1")
    assert wire.audio() is None
    assert wire.emit("response.created", response={"id": "1"}) == "started"
    assert wire.audio(event_id="delta", now=800) == "audio"
    assert wire.audio(event_id="delta", now=801) is None
    assert wire.audio(now=830) == "audio"
    assert wire.emit("response.done", response={"id": "1", "status": "completed"}) == "completed"
    assert wire.audio() is None
    assert len(client.playback.audio) == 9600
    row = Trial(route=client.route, source="synthetic", sample=1, kind="normal", status="ok",
                end_ms=200, commit_ms=250, rx_ms=client.playback.rx_ms, play_ms=850)
    assert row.rx_ms == 800
    assert summarize([row])["first_audio"]["p50_ms"] == 650
    assert "delta" not in row.model_dump_json()


@pytest.mark.parametrize("manual_stop", [True, False])
def test_higgs_truncate_heard_position(monkeypatch, manual_stop):
    wire = Replay(HiggsSession)
    wire.ready()
    wire.start()
    assert wire.emit("response.output_audio.delta", response_id="1", item_id="out",
                     content_index=1, delta=base64.b64encode(bytes(4800)).decode()) == "audio"
    current = wire.client.playback
    current.played(1200)
    with pytest.raises(ValueError):
        current.played(1199)
    with pytest.raises(ValueError):
        current.played(2401)
    wire.sent.clear()
    original = wire.client.send

    def send_after_stop(event):
        assert not current.audio
        original(event)

    monkeypatch.setattr(wire.client, "send", send_after_stop)
    if manual_stop:
        assert wire.client.interrupt() == "cancelled"
    else:
        assert wire.emit("input_audio_buffer.speech_started", item_id="user2") == "cancelled"
    expected = [{"type": "response.cancel"}] if manual_stop else []
    expected.append({"type": "conversation.item.truncate", "item_id": "out",
                     "content_index": 1, "audio_end_ms": 50})
    assert wire.sent == expected
    assert wire.client.interrupt() is None
    assert wire.audio() is None


def test_stop_queued_audio_after_generation_ends():
    wire = Replay(HiggsSession)
    wire.ready()
    wire.start()
    wire.audio()
    wire.emit("response.done", response={"id": "1", "status": "completed"})
    wire.sent.clear()
    wire.client.interrupt()
    assert [e["type"] for e in wire.sent] == ["conversation.item.truncate"]
    assert wire.sent[0]["audio_end_ms"] == 0


def test_late_events_do_not_reopen_playback(provider):
    wire = Replay(provider)
    wire.ready()
    wire.start()
    wire.audio()
    old = wire.client.playback
    assert wire.client.interrupt() == "cancelled"
    assert not old.audio
    wire.start("2")
    assert wire.audio("1") is None
    assert wire.emit("response.created", response={"id": "1"}) is None
    assert wire.emit("response.done", response={"id": "1", "status": "cancelled"}) is None
    assert wire.emit("input_audio_buffer.speech_started", item_id="user1") is None
    assert wire.audio("2") == "audio"
    first = wire.epoch
    wire.epoch = wire.client.connect()
    wire.ready()
    wire.start("2")
    assert wire.audio("2", epoch=first) is None
    assert wire.client.close(first, 1006) is None
    assert not wire.client.playback.audio
    assert wire.client.close(wire.epoch, 1006) == "disconnected"
    assert wire.audio("2") is None and wire.client.playback is None


def test_cancel_before_first_response(provider):
    wire = Replay(provider, manual=True)
    wire.ready()
    wire.client.append(bytes(640))
    wire.client.commit()
    assert wire.client.interrupt() == "cancelled"
    assert wire.emit("response.created", response={"id": "1"}) is None
    assert wire.audio("1") is None


def test_transcripts_are_optional_and_never_reported_twice(provider):
    wire = Replay(provider, transcribe=True)
    wire.ready()
    wire.start()
    kind = "conversation.item.input_audio_transcription.completed"
    assert wire.emit(kind, item_id="user1", transcript=" ") == "empty_transcript"
    assert wire.emit(kind, item_id="user1", transcript="late") is None
    assert wire.emit("response.done", response={"id": "1", "status": "completed"}) == "no_audio"
    wire.start("2")
    assert wire.emit(kind, item_id="user1", transcript="stale") is None
    assert wire.emit(kind, item_id="user2", transcript="words") == "transcript"
    assert wire.emit(kind, item_id="user2", transcript="words") is None
    assert "words" not in str(vars(wire.client))


@pytest.mark.parametrize("delta", ["", "###", "AA==", None])
def test_invalid_audio_fails_closed(provider, delta):
    wire = Replay(provider)
    wire.ready()
    wire.start()
    assert wire.audio(delta=delta) == "protocol"
    assert wire.client.state == "closed"
    assert wire.audio() is None


@pytest.mark.parametrize("error,expected", [
    ({"type": "insufficient_quota"}, "quota"), ({"code": "rate_limit_exceeded"}, "quota"),
    ({"code": "invalid_api_key"}, "auth"), ({"message": "private"}, "error"),
])
def test_error_stops_without_retry_or_logging(provider, error, expected):
    wire = Replay(provider)
    wire.ready()
    wire.start()
    wire.audio()
    count = len(wire.sent)
    assert wire.emit("error", error=error) == expected
    assert wire.client.playback is None
    assert wire.client.close(wire.epoch, 1000) is None
    assert len(wire.sent) == count


@pytest.mark.parametrize("code,reason", [(3000, "auth"), (4429, "quota"), (1013, "quota")])
def test_higgs_refusal(code, reason):
    wire = Replay(HiggsSession)
    assert wire.client.close(wire.epoch, code) == reason
    assert wire.emit("session.created") is None
    assert wire.client.state == "closed"


def test_qwen_waits_for_both_handshake_events():
    wire = Replay(QwenSession)
    assert not wire.sent
    assert wire.emit("session.updated") is None
    assert wire.emit("session.created") is None
    assert len(wire.sent) == 1
    message = wire.sent[0]
    assert message["type"] == "session.update"
    config = message["session"]
    assert config["modalities"] == ["text", "audio"]
    assert config["audio"]["input"]["format"] == {"type": "pcm", "sample_rate": 16000}
    assert config["audio"]["output"]["format"] == {"type": "pcm", "sample_rate": 24000}
    assert config["turn_detection"] == {"type": "semantic_vad"}
    assert config["input_audio_transcription"] is None
    with pytest.raises(RuntimeError):
        wire.client.append(bytes(640))
    assert wire.emit("session.updated") == "ready"
    wire.client.append(bytes(640))
    assert wire.sent[-1]["event_id"] != message["event_id"]
    manual = Replay(QwenSession, manual=True, transcribe=True)
    manual.ready()
    config = manual.sent[0]["session"]
    assert config["turn_detection"] is None
    assert config["input_audio_transcription"] == {"model": "qwen3-asr-flash-realtime"}


def test_qwen_workspace_address():
    assert QwenSession.endpoint("ws-demo") == (
        "wss://ws-demo.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime"
        "?model=qwen3.8-omni-flash-realtime"
    )
    for label in ["", "ws.fake", "ws/demo", "name@host", "ws?test=1", "a" * 64]:
        with pytest.raises(ValueError):
            QwenSession.endpoint(label)


def test_qwen_partial_reply_never_sends_unconfirmed_truncate():
    wire = Replay(QwenSession, transcribe=True)
    wire.ready()
    wire.start()
    assert wire.emit("conversation.item.input_audio_transcription.failed",
                     item_id="user1", error={"message": "private"}) == "transcript_error"
    assert wire.emit("response.output_audio.delta") is None
    assert wire.audio() == "audio"
    wire.client.playback.played(720)
    wire.sent.clear()
    assert wire.client.interrupt() == "cancelled"
    assert [e["type"] for e in wire.sent] == ["response.cancel"]
    assert wire.client.partial_playback
    assert wire.audio() is None
    assert wire.emit("response.done", response={"id": "1", "status": "completed"}) is None
    wire.start("2")
    assert not wire.client.partial_playback
    assert wire.audio("2") == "audio"
    assert wire.emit("response.done", response={"id": "2", "status": "incomplete"}) == "error"
    assert wire.client.playback is None


@pytest.mark.parametrize("code,reason", [
    ("InvalidApiKey", "auth"), ("Throttling.RateQuota", "quota"),
    ("Throttling.AllocationQuota", "quota"), ("token_expired", "auth"),
])
def test_qwen_errors_after_handshake(code, reason):
    wire = Replay(QwenSession)
    wire.ready()
    wire.start()
    assert wire.emit("error", error={"code": code}) == reason
    assert wire.audio() is None
    assert wire.client.state == "closed"


@pytest.mark.parametrize("code,reason", [(401, "auth"), (403, "auth"), (429, "quota"), (503, "error")])
def test_reject_without_sending_audio(provider, code, reason):
    wire = Replay(provider)
    assert wire.client.rejected(wire.epoch, code) == reason
    assert wire.emit("session.created") is None
    assert wire.client.state == "closed"
    assert all(e["type"] == "session.update" for e in wire.sent)
    with pytest.raises(RuntimeError):
        wire.client.append(bytes(640))
