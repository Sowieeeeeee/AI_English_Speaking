import json
import os
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from backend.app.config import PROJECT_ROOT

VALID_MODES = frozenset({"turn", "realtime"})

SESSIONS_DIR = PROJECT_ROOT / "sessions"
MAX_LIST_ITEMS = 50


@dataclass
class SessionRecord:
    session_id: str
    scenario_id: str
    mode: str = "turn"
    scene_context: dict | None = None
    context_material: dict | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    ended_at: datetime | None = None
    messages: list[dict] = field(default_factory=list)
    scoring: dict | None = None


def _ensure_sessions_dir() -> None:
    SESSIONS_DIR.mkdir(parents=True, exist_ok=True)


def _session_path(session_id: str) -> Path:
    return SESSIONS_DIR / f"{session_id}.json"


def _serialize_record(record: SessionRecord, scoring: dict | None = None) -> dict:
    return {
        "session_id": record.session_id,
        "scenario_id": record.scenario_id,
        "mode": record.mode,
        "created_at": record.created_at.isoformat(),
        "ended_at": record.ended_at.isoformat() if record.ended_at else None,
        "scene_context": record.scene_context,
        "messages": record.messages,
        "scoring": scoring or record.scoring,
    }


class SessionStore:
    def __init__(self) -> None:
        self._sessions: dict[str, SessionRecord] = {}

    # ── lifecycle ──────────────────────────────────────────────

    def create(self, scenario_id: str, mode: str = "turn") -> SessionRecord:
        session_id = str(uuid.uuid4())
        record = SessionRecord(session_id=session_id, scenario_id=scenario_id, mode=mode)
        self._sessions[session_id] = record
        return record

    def get(self, session_id: str) -> SessionRecord | None:
        return self._sessions.get(session_id)

    def get_or_load(self, session_id: str) -> SessionRecord | None:
        """Return in-memory record or load from disk (read-only snapshot)."""
        record = self._sessions.get(session_id)
        if record is not None:
            return record
        return self.load_from_disk(session_id)

    # ── scene / context helpers ────────────────────────────────

    def set_scene_context(self, session_id: str, scene_context: dict) -> bool:
        record = self._sessions.get(session_id)
        if record is None:
            return False
        record.scene_context = scene_context
        return True

    def set_context_material(self, session_id: str, context_material: dict) -> bool:
        record = self._sessions.get(session_id)
        if record is None:
            return False
        record.context_material = context_material
        return True

    def end(self, session_id: str) -> bool:
        record = self._sessions.get(session_id)
        if record is None:
            return False
        record.ended_at = datetime.now(timezone.utc)
        return True

    # ── messages ───────────────────────────────────────────────

    def append_message(self, session_id: str, role: str, text: str, **extra: object) -> bool:
        record = self._sessions.get(session_id)
        if record is None:
            return False
        entry: dict = {
            "role": role,
            "text": text,
            "at": datetime.now(timezone.utc).isoformat(),
        }
        entry.update(extra)
        record.messages.append(entry)
        return True

    def get_dialogue_history(self, session_id: str, limit: int = 20) -> list[dict]:
        record = self._sessions.get(session_id)
        if record is None:
            return []
        history: list[dict] = []
        for msg in record.messages:
            if msg.get("role") in ("user", "assistant"):
                history.append({"role": msg["role"], "text": msg["text"]})
        return history[-limit:]

    def get_transcript(self, session_id: str) -> list[dict]:
        record = self._sessions.get(session_id)
        if record is None:
            return []
        return self._build_transcript(record.messages)

    def set_scoring(self, session_id: str, scoring: dict) -> bool:
        record = self._sessions.get(session_id)
        if record is None:
            return False
        record.scoring = scoring
        return True

    # ── persistence ────────────────────────────────────────────

    def save_to_disk(self, session_id: str, scoring: dict | None = None) -> bool:
        """Persist session to sessions/{session_id}.json."""
        record = self._sessions.get(session_id)
        if record is None:
            return False
        _ensure_sessions_dir()
        data = _serialize_record(record, scoring)
        _session_path(session_id).write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        if scoring is not None:
            record.scoring = scoring
        return True

    def load_from_disk(self, session_id: str) -> SessionRecord | None:
        """Load a saved session from disk (returns a read-only-like record)."""
        path = _session_path(session_id)
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None

        record = SessionRecord(
            session_id=data.get("session_id", session_id),
            scenario_id=data.get("scenario_id", ""),
            mode=data.get("mode", "turn"),
            created_at=_parse_dt(data.get("created_at")),
            ended_at=_parse_dt(data.get("ended_at")),
            scene_context=data.get("scene_context"),
            messages=data.get("messages", []),
            scoring=data.get("scoring"),
        )
        return record

    def list_saved_sessions(
        self, limit: int = MAX_LIST_ITEMS, active_only: bool = False
    ) -> list[dict]:
        """Return metadata for saved sessions, newest first.
        If active_only is True, only return sessions that are not ended."""
        _ensure_sessions_dir()
        result: list[dict] = []
        try:
            paths = sorted(
                SESSIONS_DIR.glob("*.json"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
        except OSError:
            paths = []

        for path in paths:
            if len(result) >= limit:
                break
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                continue

            ended = data.get("ended_at")
            if active_only and ended:
                continue

            messages = data.get("messages", [])
            user_turns = sum(1 for m in messages if m.get("role") == "user")
            result.append(
                {
                    "session_id": data.get("session_id", path.stem),
                    "scenario_id": data.get("scenario_id", ""),
                    "mode": data.get("mode", "turn"),
                    "created_at": data.get("created_at", ""),
                    "ended_at": data.get("ended_at") or "",
                    "turn_count": user_turns,
                    "has_scoring": bool(data.get("scoring")),
                }
            )
        return result

    def auto_save(self, session_id: str) -> bool:
        """Save current session state to disk without ending or scoring."""
        record = self._sessions.get(session_id)
        if record is None:
            return False
        _ensure_sessions_dir()
        data = _serialize_record(record)
        _session_path(session_id).write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return True

    def delete_from_disk(self, session_id: str) -> bool:
        """Delete a saved session JSON file from disk."""
        path = _session_path(session_id)
        if not path.is_file():
            return False
        try:
            path.unlink()
        except OSError:
            return False
        return True

    def get_active_session(self, scenario_id: str) -> SessionRecord | None:
        """Find an active (not ended) session in memory for a scenario."""
        for record in self._sessions.values():
            if record.scenario_id == scenario_id and record.ended_at is None:
                return record
        return None

    def adopt_session(self, session_id: str) -> SessionRecord | None:
        """Load a session from disk into memory so it can be continued."""
        record = self.load_from_disk(session_id)
        if record is None:
            return None
        if record.ended_at is not None:
            return None  # already ended, can't resume
        record.ended_at = None  # ensure it's active
        self._sessions[session_id] = record
        return record

    # ── helpers ────────────────────────────────────────────────

    @staticmethod
    def _build_transcript(messages: list[dict]) -> list[dict]:
        turns: list[dict] = []
        for msg in messages:
            if msg.get("role") not in ("user", "assistant"):
                continue
            turns.append(
                {
                    "role": msg["role"],
                    "text": msg.get("text", ""),
                    "at": msg.get("at", ""),
                    "kind": msg.get("kind"),
                }
            )
        return turns


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except (ValueError, TypeError):
        return None


session_store = SessionStore()
