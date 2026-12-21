from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

from backend.app.api import context, dialogue, health, realtime, scenarios, session, summary
from backend.app.config import PROJECT_ROOT, get_settings
from backend.app.core.session_store import session_store
from backend.app.services.voice_http import voice_tls
from backend.app.models.schemas import (
    SessionListItem,
    SessionSummaryResponse,
)

FRONTEND_DIR = PROJECT_ROOT / "frontend"


@asynccontextmanager
async def lifespan(app: FastAPI):
    get_settings.cache_clear()
    settings = get_settings()
    app.state.mock_mode = settings.mock_mode
    if not settings.mock_mode and (settings.asr_api_key or settings.llm_api_key):
        voice_tls(trust_env=True)
    yield


app = FastAPI(
    title="AI English Speaking Coach",
    description="Scenario-based English speaking practice (scaffold).",
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(health.router, prefix="/api")
app.include_router(context.router, prefix="/api")
app.include_router(scenarios.router, prefix="/api")
app.include_router(session.router, prefix="/api")
app.include_router(dialogue.router, prefix="/api")
app.include_router(realtime.router, prefix="/api")
app.include_router(summary.router, prefix="/api")


# ── Sessions collection (outside /session prefix) ──────────────

@app.get("/api/sessions", response_model=list[SessionListItem])
def list_sessions(active: bool = False):
    """List saved sessions (newest first). Pass ?active=true for unfinished only."""
    return session_store.list_saved_sessions(active_only=active)


@app.get("/api/sessions/{session_id}", response_model=SessionSummaryResponse)
def get_saved_session(session_id: str):
    """Retrieve a saved session with transcript and scores."""
    return summary.get_session_summary(session_id)


@app.delete("/api/sessions/{session_id}")
def delete_session(session_id: str):
    """Delete a saved session from disk."""
    if not session_store.delete(session_id):
        raise HTTPException(status_code=404, detail="Session not found on disk")
    return {"session_id": session_id, "deleted": True}


if FRONTEND_DIR.is_dir():
    app.mount(
        "/",
        StaticFiles(directory=str(FRONTEND_DIR), html=True),
        name="frontend",
    )
