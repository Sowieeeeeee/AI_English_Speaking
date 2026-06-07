from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from backend.app.api import dialogue, health, scenarios, session, summary
from backend.app.config import PROJECT_ROOT, get_settings
from backend.app.core.scenario_catalog import get_scenario
from backend.app.core.session_store import session_store
from backend.app.models.schemas import (
    ScoreDetail,
    SessionListItem,
    SessionSummaryResponse,
    TranscriptTurn,
    TurnScore,
)

FRONTEND_DIR = PROJECT_ROOT / "frontend"


@asynccontextmanager
async def lifespan(app: FastAPI):
    get_settings.cache_clear()
    settings = get_settings()
    app.state.mock_mode = settings.mock_mode
    yield


app = FastAPI(
    title="AI English Speaking Coach",
    description="Scenario-based English speaking practice (scaffold).",
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(health.router, prefix="/api")
app.include_router(scenarios.router, prefix="/api")
app.include_router(session.router, prefix="/api")
app.include_router(dialogue.router, prefix="/api")
app.include_router(summary.router, prefix="/api")


# ── Sessions collection (outside /session prefix) ──────────────

@app.get("/api/sessions", response_model=list[SessionListItem])
def list_sessions(active: bool = False):
    """List saved sessions (newest first). Pass ?active=true for unfinished only."""
    return session_store.list_saved_sessions(active_only=active)


@app.get("/api/sessions/{session_id}", response_model=SessionSummaryResponse)
def get_saved_session(session_id: str):
    """Retrieve a saved session with transcript and scores."""
    from fastapi import HTTPException

    record = session_store.get_or_load(session_id)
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
        for item in record.messages
        if item.get("role") in ("user", "assistant")
    ]

    scoring_data = None
    if record.scoring:
        try:
            scoring_data = TurnScore(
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


@app.delete("/api/sessions/{session_id}")
def delete_session(session_id: str):
    """Delete a saved session from disk."""
    from fastapi import HTTPException

    if not session_store.delete_from_disk(session_id):
        raise HTTPException(status_code=404, detail="Session not found on disk")
    return {"session_id": session_id, "deleted": True}


if FRONTEND_DIR.is_dir():
    app.mount(
        "/",
        StaticFiles(directory=str(FRONTEND_DIR), html=True),
        name="frontend",
    )
