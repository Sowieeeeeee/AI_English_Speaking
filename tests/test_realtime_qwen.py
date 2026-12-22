from backend.app.config import Settings, get_settings
from backend.app.core.session_store import SessionRecord
from backend.app.services.realtime_qwen import (
    Pcm24To16Resampler,
    QwenRealtimeConfigError,
    qwen_realtime_endpoint,
    qwen_session_update,
)


def test_qwen_realtime_endpoint_uses_one_model_query(monkeypatch):
    monkeypatch.setenv(
        "REALTIME_BASE_URL",
        "wss://ws-demo.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime",
    )
    get_settings.cache_clear()
    settings = get_settings()
    assert qwen_realtime_endpoint(settings, "qwen-audio-3.1-realtime-flash") == (
        "wss://ws-demo.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime"
        "?model=qwen-audio-3.1-realtime-flash"
    )


def test_qwen_realtime_endpoint_rejects_query_or_untrusted_host():
    settings = Settings(
        model_config={"env_file": None},
        realtime_base_url="wss://example.test/api-ws/v1/realtime?model=bad",
    )
    try:
        qwen_realtime_endpoint(settings, "qwen-audio-3.1-realtime-flash")
    except QwenRealtimeConfigError as error:
        assert "official" in str(error) or "query" in str(error)
    else:
        raise AssertionError("untrusted realtime endpoint was accepted")


def test_qwen_session_update_keeps_current_mobile_audio_contract():
    settings = Settings(
        model_config={"env_file": None},
        realtime_turn_detection="push_to_talk",
        realtime_voice="longanqian_v3.1",
    )
    record = SessionRecord(session_id="s", scenario_id="ordering")
    update = qwen_session_update(settings, record, "qwen-audio-3.1-realtime-flash")
    session = update["session"]
    assert session["input_audio_format"] == "pcm"
    assert session["output_audio_format"] == "pcm"
    assert session["turn_detection"] is None
    assert session["input_audio_transcription"] == {"language": "en"}


def test_qwen_pcm24_is_streamed_as_16khz_pcm16():
    resampler = Pcm24To16Resampler()
    output = resampler.feed(b"\x00\x00" * 24_000) + resampler.flush()
    assert len(output) == 32_000
