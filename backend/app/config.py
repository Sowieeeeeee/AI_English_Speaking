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

    asr_api_key: str = ""
    asr_base_url: str = ""
    # auto | qwen | whisper — auto picks qwen when base_url contains dashscope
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
