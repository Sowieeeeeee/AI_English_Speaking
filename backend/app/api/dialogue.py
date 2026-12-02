import base64

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from backend.app.core.session_store import SessionEnded, SessionNotFound
from backend.app.models.schemas import DialogueResponse
from backend.app.services.dialogue_turn import ModelStageError, TurnInProgress, dialogue_turns

router = APIRouter(prefix="/dialogue", tags=["dialogue"])

MIN_AUDIO_BYTES = 200


@router.post("", response_model=DialogueResponse)
async def post_dialogue(
    session_id: str = Form(...),
    audio: UploadFile = File(...),
) -> DialogueResponse:
    """ASR user speech, then LLM assistant reply in scenario context."""
    audio_bytes = await audio.read()
    if len(audio_bytes) < MIN_AUDIO_BYTES:
        raise HTTPException(
            status_code=400,
            detail="Audio too short or empty. Please record at least one second.",
        )

    try:
        turn = await dialogue_turns.run(
            session_id, audio_bytes, audio.content_type or "audio/webm"
        )
    except SessionNotFound as exc:
        raise HTTPException(status_code=404, detail="Session not found") from exc
    except SessionEnded as exc:
        raise HTTPException(status_code=400, detail="Session already ended") from exc
    except TurnInProgress as exc:
        raise HTTPException(status_code=409, detail="A turn is already in progress") from exc
    except ModelStageError as exc:
        raise HTTPException(status_code=502, detail=f"{exc} failed. Please try again.") from exc

    return DialogueResponse(
        session_id=session_id,
        transcript=turn.transcription.text,
        assistant_reply=turn.reply.text,
        role_label=turn.role_label,
        mock_asr=turn.transcription.mock,
        mock_llm=turn.reply.mock,
        asr_engine=turn.transcription.engine,
        assistant_audio_base64=base64.b64encode(turn.speech.audio).decode("ascii"),
        assistant_audio_mime=turn.speech.mime,
        mock_tts=turn.speech.mock,
    )
