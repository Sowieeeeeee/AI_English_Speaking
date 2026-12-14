import base64
import io
import re
from urllib.parse import urlsplit

import httpx

from backend.app.config import get_settings
from backend.app.services.voice_http import voice_tls

MOCK_BY_SCENARIO: dict[str, str] = {
    "interview": "I have five years of experience in software development.",
    "ordering": "I'd like a latte with oat milk, please.",
    "meeting": "We finished the API integration and we're on track for Friday.",
}

MOCK_DEFAULT = "Hello, I am practicing my spoken English today."

QWEN_COMPAT_BASE = "https://dashscope.aliyuncs.com/compatible-mode/v1"
QWEN_WORKSPACE_HOST = re.compile(r"([a-z0-9-]+)\.[a-z0-9-]+\.maas\.aliyuncs\.com")


def valid_qwen_key(value: str) -> bool:
    # A Base URL, numeric row ID or masked key cannot be used as a bearer token.
    return bool(re.fullmatch(r"[A-Za-z0-9_-]+", value)) and not value.isdigit()


def _qwen_host(host: str) -> bool:
    return bool(QWEN_WORKSPACE_HOST.fullmatch(host)) or host in {
        "dashscope.aliyuncs.com", "dashscope-intl.aliyuncs.com",
        "dashscope-us.aliyuncs.com", "cn-hongkong.dashscope.aliyuncs.com",
    }


def _resolve_provider() -> str:
    settings = get_settings()
    explicit = (settings.asr_provider or "auto").strip().lower()
    if explicit == "qwen":
        return "qwen"
    if explicit == "whisper":
        return "whisper"
    if explicit == "mock":
        return "mock"
    base = (settings.asr_base_url or "").strip()
    if _qwen_host(urlsplit(base).hostname or ""):
        return "qwen"
    return "whisper"


def _qwen_base_url() -> str:
    settings = get_settings()
    base = (settings.asr_base_url or "").strip().rstrip("/")
    if not base:
        return QWEN_COMPAT_BASE
    parts = urlsplit(base)
    host = parts.hostname or ""
    match = QWEN_WORKSPACE_HOST.fullmatch(host)
    if (
        parts.scheme != "https" or parts.netloc.lower() != host or not _qwen_host(host)
        or parts.path not in ("", "/compatible-mode/v1") or parts.query or parts.fragment
        or (match and match[1].isdigit())
    ):
        raise ValueError("Check the Qwen ASR Base URL from the API Key page.")
    return f"https://{host}/compatible-mode/v1"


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


def qwen_asr_payload(audio_bytes: bytes, content_type: str) -> dict:
    mime = _mime_for_content_type(content_type)
    b64 = base64.b64encode(audio_bytes).decode("ascii")
    data_uri = f"data:{mime};base64,{b64}"

    return {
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


def qwen_asr_text(body: dict) -> str:
    try:
        text = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError("Unexpected Qwen ASR response.") from exc
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Qwen ASR returned an empty transcript.")
    return text.strip()


async def _transcribe_qwen_asr(
    audio_bytes: bytes,
    content_type: str,
    api_key: str,
) -> str:
    api_key = api_key.strip()
    if not valid_qwen_key(api_key):
        raise ValueError("Check the Qwen ASR API key.")
    url = f"{_qwen_base_url()}/chat/completions"
    payload = {
        "model": get_settings().asr_model or "qwen3-asr-flash",
        **qwen_asr_payload(audio_bytes, content_type),
    }
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(120, connect=10), follow_redirects=False, verify=voice_tls(trust_env=True)
    ) as client:
        response = await client.post(
            url,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
        )
        if response.status_code != 200:
            raise httpx.HTTPStatusError(
                f"Qwen ASR HTTP {response.status_code}",
                request=response.request,
                response=response,
            )
        return qwen_asr_text(response.json())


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
