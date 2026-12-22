import base64
import logging
from dataclasses import dataclass, field

from fastapi import APIRouter, HTTPException, Request, UploadFile
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile as StarletteUploadFile

from backend.app.core.scenario_catalog import get_scenario
from backend.app.core.scenario_variants import pick_variant
from backend.app.core.learner_focus import normalize_learner_focus
from backend.app.core.session_store import VALID_MODES, SessionNotFound, session_store
from backend.app.config import get_settings, resolved_realtime_model, resolved_realtime_provider
from backend.app.models.schemas import (
    SessionEndRequest,
    SessionStartRequest,
    SessionStartResponse,
    SessionResumeRequest,
    TranscriptResponse,
    TranscriptTurn,
)
from backend.app.services import context_extractor, context_scene, custom_scene, scene_opening, scoring, tts
from backend.app.services.spoken_text import sanitize_for_speech

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/session", tags=["session"])
SUPPORTED_AUDIO_FORMATS = frozenset({"mp3", "pcm16"})


@dataclass
class StartRequestPayload:
    scenario_id: str
    mode: str
    context_file: UploadFile | None
    custom_scene_description: str = ""
    custom_ai_role: str = ""
    custom_user_role: str = ""
    audio_format: str = "mp3"
    context_text: str = ""
    context_filename: str = ""
    realtime_provider: str = ""
    realtime_model: str = ""
    learner_focus: list[dict] = field(default_factory=list)


def _validate_audio_format(value: str) -> str:
    audio_format = value.strip().lower()
    if audio_format not in SUPPORTED_AUDIO_FORMATS:
        raise HTTPException(status_code=400, detail="audio_format must be mp3 or pcm16")
    return audio_format


async def _maybe_synthesize_opening(
    text: str,
    *,
    audio_format: str = "mp3",
) -> tuple[str, str]:
    spoken = sanitize_for_speech(text)
    if not spoken.strip():
        return "", "audio/pcm" if audio_format == "pcm16" else "audio/mpeg"
    try:
        audio_bytes, _, mime = await tts.synthesize(spoken, audio_format=audio_format)
        if audio_bytes:
            return base64.b64encode(audio_bytes).decode("ascii"), mime
    except Exception as exc:
        logger.warning("Opening TTS failed: %s", exc)
    return "", "audio/pcm" if audio_format == "pcm16" else "audio/mpeg"


def _append_context_to_scene_description(
    scene_description: str,
    context_material: dict | None,
) -> str:
    if not context_material:
        return scene_description
    label = (
        context_material.get("label_en")
        or context_material.get("label")
        or "Material"
    )
    filename = context_material.get("filename") or ""
    preview = context_material.get("preview") or ""
    line = f"Loaded {label}: {filename}"
    if preview:
        line += f" ({preview})"
    if scene_description:
        return f"{scene_description}\n{line}"
    return line


def _role_label_for_session(record, scenario) -> str:
    if record.scene_context and record.scene_context.get("role_label"):
        return str(record.scene_context["role_label"])
    if scenario:
        return scenario.role_label
    return "Assistant"


async def _parse_start_request(request: Request) -> StartRequestPayload:
    content_type = request.headers.get("content-type", "")
    context_file: UploadFile | None = None

    if "application/json" in content_type:
        payload = SessionStartRequest.model_validate(await request.json())
        return StartRequestPayload(
            scenario_id=payload.scenario_id,
            mode=payload.mode,
            context_file=None,
            custom_scene_description=payload.custom_scene_description or "",
            custom_ai_role=payload.custom_ai_role or "",
            custom_user_role=payload.custom_user_role or "",
            audio_format=_validate_audio_format(payload.audio_format),
            context_text=payload.context_text or "",
            context_filename=payload.context_filename or "",
            realtime_provider=payload.realtime_provider or "",
            realtime_model=payload.realtime_model or "",
            learner_focus=normalize_learner_focus(
                [item.model_dump() for item in payload.learner_focus]
            ),
        )

    if "multipart/form-data" in content_type or "application/x-www-form-urlencoded" in content_type:
        form = await request.form()
        scenario_id = str(form.get("scenario_id") or "").strip()
        mode = str(form.get("mode") or "turn").strip()
        if not scenario_id:
            raise HTTPException(status_code=400, detail="scenario_id is required")
        raw_file = form.get("context_file")
        if isinstance(raw_file, StarletteUploadFile) and raw_file.filename:
            context_file = raw_file  # type: ignore[assignment]
        return StartRequestPayload(
            scenario_id=scenario_id,
            mode=mode,
            context_file=context_file,
            custom_scene_description=str(form.get("custom_scene_description") or "").strip(),
            custom_ai_role=str(form.get("custom_ai_role") or "").strip(),
            custom_user_role=str(form.get("custom_user_role") or "").strip(),
            audio_format=_validate_audio_format(str(form.get("audio_format") or "mp3")),
            context_text=str(form.get("context_text") or "").strip(),
            context_filename=str(form.get("context_filename") or "").strip(),
            realtime_provider=str(form.get("realtime_provider") or "").strip(),
            realtime_model=str(form.get("realtime_model") or "").strip(),
        )

    raise HTTPException(
        status_code=415,
        detail="Use application/json or multipart/form-data for /api/session/start",
    )


@router.post("/start", response_model=SessionStartResponse)
async def start_session(request: Request) -> SessionStartResponse:
    payload = await _parse_start_request(request)

    scenario = get_scenario(payload.scenario_id)
    if scenario is None:
        raise HTTPException(status_code=404, detail=f"Unknown scenario: {payload.scenario_id}")

    session_mode = payload.mode if payload.mode in VALID_MODES else "turn"

    realtime_provider = ""
    realtime_model = ""
    if session_mode == "realtime":
        try:
            settings = get_settings()
            realtime_provider = resolved_realtime_provider(
                payload.realtime_provider or settings.realtime_provider
            )
            realtime_model = resolved_realtime_model(
                realtime_provider,
                payload.realtime_model or None,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    context_material: dict | None = None
    if payload.context_file is not None and payload.context_file.filename:
        context_material = await context_extractor.extract_context_material(
            scenario.id,
            payload.context_file,
        )
    elif payload.context_text.strip():
        context_material = context_extractor.build_context_material_from_text(
            scenario.id,
            payload.context_text,
            filename=payload.context_filename or "selected-material.txt",
        )

    scene_context: dict | None = None
    variant_id = ""
    variant_label = ""
    variant_label_zh = ""
    scene_hint = ""
    scene_description = ""
    mock_opening = False
    opening_audio_base64 = ""
    opening_audio_mime = "audio/mpeg"
    opening_reply = scenario.opening_reply
    practice_hint = scenario.practice_hint
    role_label = scenario.role_label

    if payload.scenario_id == "custom":
        if not payload.custom_scene_description.strip():
            raise HTTPException(
                status_code=400,
                detail="custom_scene_description is required for custom scenario.",
            )
        try:
            scene_context, mock_opening = await custom_scene.generate_from_description(
                payload.custom_scene_description,
                ai_role=payload.custom_ai_role,
                user_role=payload.custom_user_role,
                context_material=context_material,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        scene_description = _append_context_to_scene_description(
            scene_context.get("scene_description") or scene_context.get("scene_description_zh", ""),
            context_material,
        )
        scene_context["scene_description"] = scene_description
        opening_reply = scene_context["opening_reply"]
        variant_id = scene_context["variant_id"]
        variant_label = scene_context["variant_label_en"]
        variant_label_zh = scene_context["variant_label_zh"]
        scene_hint = scene_context.get("scene_hint") or scene_context.get("scene_hint_zh", "")
        practice_hint = scene_context.get("practice_hint") or practice_hint
        role_label = scene_context.get("role_label") or role_label
        if session_mode == "realtime":
            opening_audio_base64, opening_audio_mime = await _maybe_synthesize_opening(
                opening_reply,
                audio_format=payload.audio_format,
            )
    else:
        derived_from_upload = bool(context_material)
        variant = None
        if context_material:
            variant, _ = await context_scene.derive_variant_from_context(scenario, context_material)
        elif session_mode == "realtime":
            variant = pick_variant(scenario.id)

        if variant is not None:
            scene_context, mock_opening = await scene_opening.generate_realtime_opening(
                scenario,
                variant,
                context_material=context_material,
                derived_from_upload=derived_from_upload,
            )
            scene_description = _append_context_to_scene_description(
                scene_context.get("scene_description") or scene_context.get("scene_description_zh", ""),
                context_material,
            )
            scene_context["scene_description"] = scene_description
            opening_reply = scene_context["opening_reply"]
            variant_id = scene_context["variant_id"]
            variant_label = scene_context["variant_label_en"]
            variant_label_zh = scene_context["variant_label_zh"]
            scene_hint = scene_context.get("scene_hint") or scene_context.get("scene_hint_zh", "")
            if session_mode == "realtime":
                opening_audio_base64, opening_audio_mime = await _maybe_synthesize_opening(
                    opening_reply,
                    audio_format=payload.audio_format,
                )

    record = await run_in_threadpool(
        session_store.create,
        scenario.id,
        session_mode,
        opening_reply=opening_reply,
        variant_id=variant_id,
        scene_context=scene_context,
        context_material=context_material,
        realtime_provider=realtime_provider,
        realtime_model=realtime_model,
        learner_focus=payload.learner_focus,
    )

    return SessionStartResponse(
        session_id=record.session_id,
        scenario_id=scenario.id,
        scenario_name=scenario.name,
        role_label=role_label,
        theme=scenario.theme,
        mode=session_mode,  # type: ignore[arg-type]
        opening_reply=opening_reply,
        practice_hint=practice_hint,
        variant_id=variant_id,
        variant_label=variant_label,
        variant_label_zh=variant_label_zh,
        scene_hint=scene_hint,
        scene_description=scene_description,
        mock_opening=mock_opening,
        opening_audio_base64=opening_audio_base64,
        opening_audio_mime=opening_audio_mime,
        context_loaded=bool(context_material),
        context_type=(context_material or {}).get("context_type", ""),
        context_filename=(context_material or {}).get("filename", ""),
        context_preview=(context_material or {}).get("preview", ""),
        context_excerpt=(context_material or {}).get("excerpt", ""),
        context_char_count=int((context_material or {}).get("char_count") or 0),
        extraction_method=(context_material or {}).get("extraction_method", ""),
        context_has_structure=bool((context_material or {}).get("structure_version")),
        context_page_count=int((context_material or {}).get("page_count") or 0),
        context_outline=(context_material or {}).get("outline_text", ""),
        realtime_provider=realtime_provider or "pipeline",
        realtime_model=realtime_model or "pipeline-asr-llm-tts",
    )


@router.get("/{session_id}/transcript", response_model=TranscriptResponse)
def get_session_transcript(session_id: str) -> TranscriptResponse:
    record = session_store.get(session_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Session not found")

    scenario = get_scenario(record.scenario_id)
    scenario_name = scenario.name if scenario else record.scenario_id
    role_label = _role_label_for_session(record, scenario)

    turns = [
        TranscriptTurn(
            role=item["role"],
            text=item["text"],
            at=item.get("at", ""),
            kind=item.get("kind"),
        )
        for item in record.transcript()
    ]

    return TranscriptResponse(
        session_id=session_id,
        scenario_id=record.scenario_id,
        scenario_name=scenario_name,
        role_label=role_label,
        mode=record.mode,  # type: ignore[arg-type]
        turns=turns,
    )


@router.post("/end")
async def end_session(body: SessionEndRequest) -> dict:
    session_id = body.session_id
    try:
        record = await run_in_threadpool(session_store.end, session_id)
        scoring_result = record.scoring
        if scoring_result is None:
            try:
                scoring_result = await scoring.score_session(record.transcript(), record.scenario_id)
            except Exception:
                logger.exception("Scoring failed for %s", session_id)
            if scoring_result is not None:
                await run_in_threadpool(session_store.save_scoring, session_id, scoring_result)
    except SessionNotFound as exc:
        raise HTTPException(status_code=404, detail="Session not found") from exc

    return {
        "session_id": session_id,
        "status": "ended",
        "scored": scoring_result is not None,
    }


@router.post("/{session_id}/rescore")
async def rescore_session(session_id: str) -> dict:
    record = session_store.get(session_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Session not found")
    if record.ended_at is None:
        raise HTTPException(status_code=409, detail="Session must be ended before scoring")
    scoring_result = await scoring.score_session(record.transcript(), record.scenario_id)
    await run_in_threadpool(session_store.replace_scoring, session_id, scoring_result)
    from backend.app.api.summary import get_session_summary

    return get_session_summary(session_id).model_dump()


@router.post("/{session_id}/autosave")
def autosave_session(session_id: str) -> dict:
    """Compatibility endpoint. All session changes are already persisted."""
    if session_store.get(session_id) is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"session_id": session_id, "saved": True}


@router.post("/{session_id}/resume")
async def resume_session(
    session_id: str,
    body: SessionResumeRequest | None = None,
) -> SessionStartResponse:
    """Resume an interrupted session."""
    record = session_store.get(session_id)
    if record is None or record.ended_at is not None:
        raise HTTPException(status_code=404, detail="Session not found or already ended")

    scenario = get_scenario(record.scenario_id)
    if scenario is None:
        raise HTTPException(status_code=404, detail=f"Unknown scenario: {record.scenario_id}")

    role_label = _role_label_for_session(record, scenario)
    opening_reply = ""
    for msg in record.messages:
        if msg.get("role") == "assistant" and msg.get("kind") == "opening":
            opening_reply = msg.get("text", "")
            break

    scene_context = record.scene_context or {}
    audio_format = body.audio_format if body is not None else "mp3"
    opening_audio_base64 = ""
    opening_audio_mime = "audio/pcm" if audio_format == "pcm16" else "audio/mpeg"
    if opening_reply:
        opening_audio_base64, opening_audio_mime = await _maybe_synthesize_opening(
            opening_reply,
            audio_format=audio_format,
        )

    return SessionStartResponse(
        session_id=session_id,
        scenario_id=record.scenario_id,
        scenario_name=scenario.name,
        role_label=role_label,
        theme=scenario.theme,
        mode=record.mode,  # type: ignore[arg-type]
        opening_reply=opening_reply,
        practice_hint=scene_context.get("practice_hint") or scenario.practice_hint,
        variant_id=scene_context.get("variant_id") or "",
        variant_label=scene_context.get("variant_label_en") or "",
        variant_label_zh=scene_context.get("variant_label_zh") or "",
        scene_hint=scene_context.get("scene_hint") or scene_context.get("scene_hint_zh") or "",
        scene_description=scene_context.get("scene_description") or scene_context.get("scene_description_zh") or "",
        mock_opening=True,
        opening_audio_base64=opening_audio_base64,
        opening_audio_mime=opening_audio_mime,
        context_loaded=bool(record.context_material),
        context_type=(record.context_material or {}).get("context_type", ""),
        context_filename=(record.context_material or {}).get("filename", ""),
        context_preview=(record.context_material or {}).get("preview", ""),
        context_excerpt=(record.context_material or {}).get("excerpt", ""),
        context_char_count=int((record.context_material or {}).get("char_count") or 0),
        extraction_method=(record.context_material or {}).get("extraction_method", ""),
        context_has_structure=bool((record.context_material or {}).get("structure_version")),
        context_page_count=int((record.context_material or {}).get("page_count") or 0),
        context_outline=(record.context_material or {}).get("outline_text", ""),
        resume_session_id="",
        realtime_provider=record.realtime_provider or "pipeline",
        realtime_model=record.realtime_model or "pipeline-asr-llm-tts",
    )
