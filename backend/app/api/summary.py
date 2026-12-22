from fastapi import APIRouter, HTTPException

from backend.app.core.scenario_catalog import get_scenario
from backend.app.core.session_store import session_store
from backend.app.models.schemas import (
    ScoreDetail,
    SessionSummaryResponse,
    TranscriptTurn,
    TurnScore,
)

router = APIRouter(prefix="/session", tags=["summary"])


@router.get("/{session_id}/summary", response_model=SessionSummaryResponse)
def get_session_summary(session_id: str) -> SessionSummaryResponse:
    """Return full session transcript with scoring (if available)."""
    record = session_store.get(session_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Session not found")

    scenario = get_scenario(record.scenario_id)
    scenario_name = scenario.name if scenario else record.scenario_id

    if record.scene_context and record.scene_context.get("role_label"):
        role_label = str(record.scene_context["role_label"])
    elif scenario:
        role_label = scenario.role_label
    else:
        role_label = "Assistant"

    turns = [
        TranscriptTurn(
            role=item["role"],
            text=item["text"],
            at=item.get("at", ""),
            kind=item.get("kind"),
        )
        for item in record.transcript()
    ]

    scoring_data = None
    if record.scoring:
        try:
            scoring_data = TurnScore(
                status=record.scoring.get("status", "completed"),
                error=record.scoring.get("error", ""),
                scored_at=record.scoring.get("scored_at", ""),
                mock=record.scoring.get("mock", True),
                turns=[
                    ScoreDetail(
                        turn_index=t.get("turn_index", i),
                        grammar=t.get("grammar", 0),
                        fluency=t.get("fluency", 0),
                        relevance=t.get("relevance", 0),
                        vocabulary=t.get("vocabulary", 0),
                        overall=t.get("overall", 0),
                        feedback=t.get("feedback", ""),
                        correction=t.get("correction", ""),
                        has_chinese=t.get("has_chinese", False),
                        knowledge_point=t.get("knowledge_point", ""),
                        knowledge_point_label=t.get("knowledge_point_label", ""),
                        wrong_span=t.get("wrong_span", ""),
                        suggested_span=t.get("suggested_span", ""),
                    )
                    for i, t in enumerate(record.scoring.get("turns", []))
                ],
                summary_audio_text=record.scoring.get("summary_audio_text", ""),
                keywords=record.scoring.get("keywords", []),
            )
        except Exception:
            scoring_data = None

    context_filename = ""
    if record.context_material:
        context_filename = record.context_material.get("filename", "")

    return SessionSummaryResponse(
        session_id=session_id,
        scenario_id=record.scenario_id,
        scenario_name=scenario_name,
        role_label=role_label,
        mode=record.mode,  # type: ignore[arg-type]
        turns=turns,
        scoring=scoring_data,
        context_loaded=bool(record.context_material),
        context_filename=context_filename,
    )
