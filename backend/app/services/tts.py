"""CosyVoice TTS via Alibaba Cloud DashScope (Bailian)."""

import asyncio

from backend.app.config import get_settings

DASHSCOPE_WS_URL = "wss://dashscope.aliyuncs.com/api-ws/v1/inference"


def _effective_tts_key() -> str:
    settings = get_settings()
    return (settings.tts_api_key or settings.llm_api_key or settings.asr_api_key or "").strip()


def _synthesize_sync(text: str, api_key: str, model: str, voice: str) -> bytes:
    import dashscope
    from dashscope.audio.tts_v2 import SpeechSynthesizer

    dashscope.api_key = api_key
    dashscope.base_websocket_api_url = DASHSCOPE_WS_URL

    synthesizer = SpeechSynthesizer(model=model, voice=voice, language_hints=["en"])
    audio = synthesizer.call(text)
    if not audio:
        raise ValueError("CosyVoice returned empty audio.")
    return audio


async def synthesize(text: str) -> tuple[bytes, bool, str]:
    """
    Synthesize English speech for assistant reply.
    Returns (audio_bytes, used_mock, mime_type).
    """
    settings = get_settings()
    cleaned = (text or "").strip()
    if not cleaned:
        return b"", True, "audio/mpeg"

    if not settings.tts_enabled:
        return b"", True, "audio/mpeg"

    api_key = _effective_tts_key()
    if not api_key:
        return b"", True, "audio/mpeg"

    model = settings.tts_model or "cosyvoice-v3-flash"
    voice = settings.tts_voice or "longanyang"

    audio = await asyncio.to_thread(
        _synthesize_sync,
        cleaned,
        api_key,
        model,
        voice,
    )
    return audio, False, "audio/mpeg"
