import base64
import io

import httpx

from backend.app.config import get_settings

MOCK_BY_SCENARIO: dict[str, str] = {
    "interview": "I have five years of experience in software development.",
    "ordering": "I'd like a latte with oat milk, please.",
    "meeting": "We finished the API integration and we're on track for Friday.",
}

MOCK_DEFAULT = "Hello, I am practicing my spoken English today."

QWEN_COMPAT_BASE = "https://dashscope.aliyuncs.com/compatible-mode/v1"


def _resolve_provider() -> str:
    settings = get_settings()
    explicit = (settings.asr_provider or "auto").strip().lower()
    if explicit == "qwen":
        return "qwen"
    if explicit == "whisper":
        return "whisper"
    if explicit == "mock":
        return "mock"
    base = (settings.asr_base_url or "").lower()
    if "dashscope" in base:
        return "qwen"
    return "whisper"


def _qwen_base_url() -> str:
    settings = get_settings()
    base = (settings.asr_base_url or "").strip().rstrip("/")
    if "dashscope" in base.lower():
        return base
    return QWEN_COMPAT_BASE.rstrip("/")


def _mime_for_content_type(content_type: str) -> str:
    ct = content_type.lower().split(";")[0].strip()
    return {
        "audio/webm": "audio/webm",
        "audio/wav": "audio/wav",
        "audio/x-wav": "audio/wav",
        "audio/mpeg": "audio/mpeg",
        "audio/mp3": "audio/mpeg",
        "audio/mp4": "audio/mp4",
        "audio/ogg": "audio/ogg",
    }.get(ct, "audio/webm")


async def transcribe(
    audio_bytes: bytes,
    content_type: str = "audio/webm",
    *,
    scenario_id: str | None = None,
) -> tuple[str, bool, str]:
    """
    Transcribe speech to text.
    Returns (transcript, used_mock, asr_engine).
    """
    settings = get_settings()

    provider = _resolve_provider()
    if settings.mock_mode or provider == "mock" or not settings.asr_api_key.strip():
        text = MOCK_BY_SCENARIO.get(scenario_id or "", MOCK_DEFAULT)
        return text, True, "mock"

    if provider == "qwen":
        text = await _transcribe_qwen_asr(audio_bytes, content_type, settings.asr_api_key)
        return text, False, "qwen"

    text = await _transcribe_openai_whisper(audio_bytes, content_type, settings.asr_api_key)
    return text, False, "whisper"


async def _transcribe_qwen_asr(
    audio_bytes: bytes,
    content_type: str,
    api_key: str,
) -> str:
    """通义千问 Qwen3-ASR-Flash via DashScope OpenAI-compatible API."""
    settings = get_settings()
    base_url = _qwen_base_url()
    url = f"{base_url}/chat/completions"

    mime = _mime_for_content_type(content_type)
    b64 = base64.b64encode(audio_bytes).decode("ascii")
    data_uri = f"data:{mime};base64,{b64}"

    payload = {
        "model": settings.asr_model or "qwen3-asr-flash",
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "input_audio",
                        "input_audio": {"data": data_uri},
                    }
                ],
            }
        ],
        "stream": False,
        "asr_options": {
            "enable_itn": False,
            "language": "en",
        },
    }

    async with httpx.AsyncClient(timeout=120.0) as client:
        response = await client.post(
            url,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
        )
        if response.is_error:
            err_preview = response.text[:300]
            raise httpx.HTTPStatusError(
                f"Qwen ASR {response.status_code}: {err_preview}",
                request=response.request,
                response=response,
            )
        body = response.json()

    try:
        text = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError(f"Unexpected Qwen ASR response: {body}") from exc

    text = (text or "").strip()
    if not text:
        raise ValueError("Qwen ASR returned an empty transcript.")
    return text


async def _transcribe_openai_whisper(
    audio_bytes: bytes,
    content_type: str,
    api_key: str,
) -> str:
    """OpenAI-compatible Whisper transcription endpoint."""
    settings = get_settings()
    base_url = (settings.asr_base_url or "https://api.openai.com/v1").rstrip("/")
    url = f"{base_url}/audio/transcriptions"

    filename = "audio.webm"
    if "wav" in content_type:
        filename = "audio.wav"
    elif "mp4" in content_type or "m4a" in content_type:
        filename = "audio.m4a"

    files = {"file": (filename, io.BytesIO(audio_bytes), content_type)}
    data = {"model": settings.whisper_model.strip() or "whisper-1", "language": "en"}

    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.post(
            url,
            headers={"Authorization": f"Bearer {api_key}"},
            files=files,
            data=data,
        )
        response.raise_for_status()
        payload = response.json()

    text = (payload.get("text") or "").strip()
    if not text:
        raise ValueError("ASR returned an empty transcript.")
    return text
