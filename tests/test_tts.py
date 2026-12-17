import asyncio

import pytest

from backend.app.config import get_settings
from backend.app.services import tts


@pytest.fixture(autouse=True)
def _clear_settings_cache() -> None:
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_synthesize_empty_text_returns_mock():
    audio, mock, mime = asyncio.run(tts.synthesize("   "))
    assert audio == b""
    assert mock is True
    assert mime == "audio/mpeg"


def test_synthesize_without_api_key_returns_mock(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("TTS_API_KEY", "")
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("ASR_API_KEY", "")
    monkeypatch.setenv("TTS_ENABLED", "true")
    get_settings.cache_clear()

    audio, mock, mime = asyncio.run(
        tts.synthesize("Hello, welcome to the interview.")
    )
    assert audio == b""
    assert mock is True
    assert mime == "audio/mpeg"


def test_synthesize_calls_cosyvoice(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("TTS_API_KEY", "sk-test")
    monkeypatch.setenv("TTS_ENABLED", "true")
    get_settings.cache_clear()

    def fake_sync(text: str, api_key: str, model: str, voice: str) -> bytes:
        assert text == "Good morning."
        assert api_key == "sk-test"
        assert model == "cosyvoice-v3-flash"
        assert voice == "longanyang"
        return b"fake-mp3-bytes"

    monkeypatch.setattr(tts, "_synthesize_sync", fake_sync)

    audio, mock, mime = asyncio.run(tts.synthesize("Good morning."))
    assert audio == b"fake-mp3-bytes"
    assert mock is False
    assert mime == "audio/mpeg"


def test_synthesize_can_request_mobile_pcm16(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("TTS_API_KEY", "sk-test")
    monkeypatch.setenv("TTS_ENABLED", "true")
    get_settings.cache_clear()
    seen: list[str] = []

    def fake_sync(
        text: str,
        api_key: str,
        model: str,
        voice: str,
        audio_format: str,
    ) -> bytes:
        seen.append(audio_format)
        return b"fake-pcm-bytes"

    monkeypatch.setattr(tts, "_synthesize_sync", fake_sync)

    audio, mock, mime = asyncio.run(
        tts.synthesize("Good morning.", audio_format="pcm16")
    )
    assert audio == b"fake-pcm-bytes"
    assert mock is False
    assert mime == "audio/pcm"
    assert seen == ["pcm16"]
