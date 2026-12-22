from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    mock_mode: bool = True

    llm_api_key: str = ""
    llm_base_url: str = ""
    llm_model: str = ""
    llm_dialogue_model: str = ""
    llm_scene_model: str = ""

    # Realtime model selection is kept on the gateway. The mobile app only
    # receives a short-lived session result and never needs a provider key.
    realtime_provider: str = "pipeline"
    realtime_model: str = "qwen-audio-3.1-realtime-flash"
    realtime_api_key: str = ""
    realtime_base_url: str = ""
    realtime_workspace_id: str = ""
    realtime_voice: str = "longanqian_v3.1"
    realtime_turn_detection: str = "push_to_talk"

    asr_api_key: str = ""
    asr_base_url: str = ""
    # Auto recognizes both DashScope and workspace-specific Qwen endpoints.
    asr_provider: str = "auto"
    asr_model: str = "qwen3-asr-flash"
    whisper_model: str = "whisper-1"

    tts_enabled: bool = True
    tts_api_key: str = ""
    tts_base_url: str = ""
    tts_model: str = "cosyvoice-v3-flash"
    tts_voice: str = "longanyang"

    ocr_api_key: str = ""
    ocr_model: str = "qwen-vl-ocr-2025-11-20"


REALTIME_PROVIDER_PIPELINE = "pipeline"
REALTIME_PROVIDER_QWEN_AUDIO = "qwen_audio"
REALTIME_PROVIDERS = frozenset({REALTIME_PROVIDER_PIPELINE, REALTIME_PROVIDER_QWEN_AUDIO})
QWEN_REALTIME_MODELS = frozenset(
    {
        "qwen-audio-3.1-realtime-flash",
        "qwen-audio-3.1-realtime-plus",
        "qwen-audio-3.0-realtime-flash",
        "qwen-audio-3.0-realtime-plus",
    }
)


def normalize_realtime_provider(value: str | None) -> str:
    normalized = (value or REALTIME_PROVIDER_PIPELINE).strip().lower().replace("-", "_")
    aliases = {
        "legacy": REALTIME_PROVIDER_PIPELINE,
        "default": REALTIME_PROVIDER_PIPELINE,
        "qwen": REALTIME_PROVIDER_QWEN_AUDIO,
        "qwen_audio": REALTIME_PROVIDER_QWEN_AUDIO,
    }
    normalized = aliases.get(normalized, normalized)
    if normalized not in REALTIME_PROVIDERS:
        raise ValueError("Unsupported realtime provider.")
    return normalized


@lru_cache
def get_settings() -> Settings:
    return Settings()


def asr_is_configured() -> bool:
    settings = get_settings()
    return bool(settings.asr_api_key.strip()) and not settings.mock_mode


def resolved_asr_provider() -> str:
    from backend.app.services.asr import _resolve_provider

    return _resolve_provider()


def llm_is_configured() -> bool:
    settings = get_settings()
    return bool((settings.llm_api_key or settings.asr_api_key or "").strip())


def resolved_llm_dialogue_model() -> str:
    settings = get_settings()
    if settings.llm_dialogue_model.strip():
        return settings.llm_dialogue_model.strip()
    if settings.llm_model.strip():
        return settings.llm_model.strip()
    return "qwen-turbo"


def resolved_llm_scene_model() -> str:
    settings = get_settings()
    if settings.llm_scene_model.strip():
        return settings.llm_scene_model.strip()
    if settings.llm_model.strip():
        return settings.llm_model.strip()
    return "qwen-plus"


def resolved_realtime_provider(value: str | None = None) -> str:
    settings = get_settings()
    return normalize_realtime_provider(value if value is not None else settings.realtime_provider)


def resolved_realtime_model(
    provider: str | None = None,
    value: str | None = None,
) -> str:
    selected_provider = resolved_realtime_provider(provider)
    settings = get_settings()
    if selected_provider == REALTIME_PROVIDER_PIPELINE:
        return "pipeline-asr-llm-tts"
    model = (value if value is not None else settings.realtime_model).strip()
    if not model:
        model = "qwen-audio-3.1-realtime-flash"
    if model not in QWEN_REALTIME_MODELS:
        raise ValueError("Unsupported Qwen realtime model.")
    return model


def realtime_is_configured(provider: str | None = None) -> bool:
    settings = get_settings()
    selected_provider = resolved_realtime_provider(provider)
    if selected_provider == REALTIME_PROVIDER_PIPELINE:
        return bool((settings.asr_api_key or settings.llm_api_key or "").strip()) or settings.mock_mode
    return bool(
        (
            settings.realtime_api_key
            or settings.llm_api_key
            or settings.asr_api_key
            or ""
        ).strip()
    ) and not settings.mock_mode


def tts_is_configured() -> bool:
    settings = get_settings()
    return bool(_tts_key(settings)) and settings.tts_enabled


def _tts_key(settings: Settings) -> str:
    return (settings.tts_api_key or settings.llm_api_key or settings.asr_api_key or "").strip()


def ocr_is_configured() -> bool:
    settings = get_settings()
    return bool(_ocr_key(settings)) and not settings.mock_mode


def _ocr_key(settings: Settings) -> str:
    return (
        settings.ocr_api_key
        or settings.llm_api_key
        or settings.asr_api_key
        or ""
    ).strip()
