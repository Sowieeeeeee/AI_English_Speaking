"""CosyVoice TTS via Alibaba Cloud DashScope (Bailian)."""

import asyncio

from backend.app.config import get_settings

DASHSCOPE_WS_URL = "wss://dashscope.aliyuncs.com/api-ws/v1/inference"
DEFAULT_AUDIO_FORMAT = "mp3"


def normalize_audio_format(value: str | None) -> str:
    """Return the small set of output formats supported by the app."""
    return "pcm16" if (value or "").strip().lower() == "pcm16" else DEFAULT_AUDIO_FORMAT


def audio_mime_type(audio_format: str | None) -> str:
    return "audio/pcm" if normalize_audio_format(audio_format) == "pcm16" else "audio/mpeg"


def _effective_tts_key() -> str:
    settings = get_settings()
    return (settings.tts_api_key or settings.llm_api_key or settings.asr_api_key or "").strip()


def _synthesize_sync(
    text: str,
    api_key: str,
    model: str,
    voice: str,
    audio_format: str = DEFAULT_AUDIO_FORMAT,
) -> bytes:
    import dashscope
    from dashscope.audio.tts_v2 import AudioFormat, SpeechSynthesizer

    dashscope.api_key = api_key
    dashscope.base_websocket_api_url = DASHSCOPE_WS_URL

    requested_format = normalize_audio_format(audio_format)
    output_format = (
        AudioFormat.PCM_16000HZ_MONO_16BIT
        if requested_format == "pcm16"
        else AudioFormat.DEFAULT
    )
    synthesizer = SpeechSynthesizer(
        model=model,
        voice=voice,
        format=output_format,
        language_hints=["en"],
    )
    audio = synthesizer.call(text)
    if not audio:
        raise ValueError("CosyVoice returned empty audio.")
    return audio


async def synthesize(
    text: str,
    *,
    audio_format: str = DEFAULT_AUDIO_FORMAT,
) -> tuple[bytes, bool, str]:
    """
    Synthesize English speech for assistant reply.
    Returns (audio_bytes, used_mock, mime_type).
    """
    settings = get_settings()
    requested_format = normalize_audio_format(audio_format)
    mime = audio_mime_type(requested_format)
    cleaned = (text or "").strip()
    if not cleaned:
        return b"", True, mime

    if not settings.tts_enabled:
        return b"", True, mime

    api_key = _effective_tts_key()
    if not api_key:
        return b"", True, mime

    model = settings.tts_model or "cosyvoice-v3-flash"
    voice = settings.tts_voice or "longanyang"

    if requested_format == DEFAULT_AUDIO_FORMAT:
        audio = await asyncio.to_thread(
            _synthesize_sync,
            cleaned,
            api_key,
            model,
            voice,
        )
    else:
        audio = await asyncio.to_thread(
            _synthesize_sync,
            cleaned,
            api_key,
            model,
            voice,
            requested_format,
        )
    return audio, False, mime
