import base64
import logging

import httpx
from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from backend.app.core.scenario_catalog import get_scenario
from backend.app.core.session_store import session_store
from backend.app.models.schemas import DialogueResponse
from backend.app.services import asr, llm, tts

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/dialogue", tags=["dialogue"])

MIN_AUDIO_BYTES = 200


@router.post("", response_model=DialogueResponse)
async def post_dialogue(
    session_id: str = Form(...),
    audio: UploadFile = File(...),
) -> DialogueResponse:
    """ASR user speech, then LLM assistant reply in scenario context."""
    record = session_store.get(session_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Session not found")
    if record.ended_at is not None:
        raise HTTPException(status_code=400, detail="Session already ended")

    scenario = get_scenario(record.scenario_id)
    if record.scene_context and record.scene_context.get("role_label"):
        role_label = str(record.scene_context["role_label"])
    else:
        role_label = scenario.role_label if scenario else "Assistant"

    audio_bytes = await audio.read()
    if len(audio_bytes) < MIN_AUDIO_BYTES:
        raise HTTPException(
            status_code=400,
            detail="Audio too short or empty. Please record at least one second.",
        )

    content_type = audio.content_type or "audio/webm"
    try:
        transcript, used_mock_asr, asr_engine = await asr.transcribe(
            audio_bytes,
            content_type,
            scenario_id=record.scenario_id,
        )
    except httpx.HTTPStatusError as exc:
        err_text = exc.response.text[:400] if exc.response is not None else str(exc)
        raise HTTPException(
            status_code=502,
            detail=f"ASR provider error ({exc.response.status_code if exc.response else '?'}): {err_text}",
        ) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"ASR failed: {exc}") from exc

    session_store.append_message(
        session_id,
        role="user",
        text=transcript,
        mock_asr=used_mock_asr,
        asr_engine=asr_engine,
    )

    history = session_store.get_dialogue_history(session_id)
    try:
        assistant_reply, used_mock_llm = await llm.reply_in_scenario(
            record.scenario_id,
            history,
            scene_context=record.scene_context,
            context_material=record.context_material,
        )
    except httpx.HTTPStatusError as exc:
        err_text = exc.response.text[:400] if exc.response is not None else str(exc)
        raise HTTPException(
            status_code=502,
            detail=f"LLM provider error ({exc.response.status_code if exc.response else '?'}): {err_text}",
        ) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"LLM failed: {exc}") from exc

    session_store.append_message(
        session_id,
        role="assistant",
        text=assistant_reply,
        mock_llm=used_mock_llm,
    )

    # Auto-save current state to disk (no scoring, no end)
    try:
        session_store.auto_save(session_id)
    except Exception:
        pass

    assistant_audio_base64 = ""
    assistant_audio_mime = "audio/mpeg"
    mock_tts = True
    if assistant_reply.strip():
        try:
            audio_bytes, mock_tts, assistant_audio_mime = await tts.synthesize(assistant_reply)
            if audio_bytes:
                assistant_audio_base64 = base64.b64encode(audio_bytes).decode("ascii")
        except Exception as exc:
            logger.warning("TTS failed, client may use browser fallback: %s", exc)
            mock_tts = True

    return DialogueResponse(
        session_id=session_id,
        transcript=transcript,
        assistant_reply=assistant_reply,
        role_label=role_label,
        mock_asr=used_mock_asr,
        mock_llm=used_mock_llm,
        asr_engine=asr_engine,
        assistant_audio_base64=assistant_audio_base64,
        assistant_audio_mime=assistant_audio_mime,
        mock_tts=mock_tts,
    )
