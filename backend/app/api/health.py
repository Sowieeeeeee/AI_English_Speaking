from fastapi import APIRouter, Request

from backend.app.config import (
    asr_is_configured,
    get_settings,
    llm_is_configured,
    ocr_is_configured,
    resolved_asr_provider,
    realtime_is_configured,
    resolved_realtime_model,
    resolved_realtime_provider,
    tts_is_configured,
)

router = APIRouter(tags=["health"])


@router.get("/health")
def health(request: Request) -> dict:
    settings = get_settings()
    mock_mode = getattr(request.app.state, "mock_mode", settings.mock_mode)
    try:
        realtime_provider = resolved_realtime_provider()
        realtime_model = resolved_realtime_model(realtime_provider)
        realtime_configured = realtime_is_configured(realtime_provider)
    except ValueError:
        realtime_provider = "invalid"
        realtime_model = None
        realtime_configured = False
    return {
        "status": "ok",
        "mock_mode": mock_mode,
        "asr_configured": asr_is_configured(),
        "asr_provider": resolved_asr_provider() if asr_is_configured() else "mock",
        "asr_model": settings.asr_model if asr_is_configured() else None,
        "llm_configured": llm_is_configured(),
        "llm_model": settings.llm_model if llm_is_configured() else None,
        "tts_configured": tts_is_configured(),
        "tts_model": settings.tts_model if tts_is_configured() else None,
        "tts_voice": settings.tts_voice if tts_is_configured() else None,
        "realtime_provider": realtime_provider,
        "realtime_model": realtime_model,
        "realtime_configured": realtime_configured,
        "ocr_configured": ocr_is_configured(),
        "ocr_model": settings.ocr_model if ocr_is_configured() else None,
        "message": "AI English Speaking Coach is running.",
    }
