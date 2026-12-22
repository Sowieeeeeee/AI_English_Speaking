import json
import os
import tempfile
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock

from backend.app.config import PROJECT_ROOT

VALID_MODES = frozenset({"turn", "realtime"})
SESSIONS_DIR = PROJECT_ROOT / "sessions"
MAX_LIST_ITEMS = 50


class SessionNotFound(Exception):
    pass


class SessionEnded(Exception):
    pass


@dataclass
class SessionRecord:
    session_id: str
    scenario_id: str
    mode: str = "turn"
    scene_context: dict | None = None
    context_material: dict | None = None
    realtime_provider: str = ""
    realtime_model: str = ""
    learner_focus: list[dict] = field(default_factory=list)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    ended_at: datetime | None = None
    messages: list[dict] = field(default_factory=list)
    scoring: dict | None = None

    def dialogue_history(self, limit: int = 20) -> list[dict]:
        history = [
            {"role": msg["role"], "text": msg.get("text", "")}
            for msg in self.messages
            if msg.get("role") in ("user", "assistant")
        ]
        return history[-limit:]

    def transcript(self) -> list[dict]:
        return [
            {
                "role": msg["role"],
                "text": msg.get("text", ""),
                "at": msg.get("at", ""),
                "kind": msg.get("kind"),
            }
            for msg in self.messages
            if msg.get("role") in ("user", "assistant")
        ]


def _parse_dt(value: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(value) if value else None
    except (ValueError, TypeError):
        return None


def _message(role: str, text: str, **metadata: object) -> dict:
    return {
        "role": role,
        "text": text,
        "at": datetime.now(timezone.utc).isoformat(),
        **metadata,
    }


class SessionStore:
    """Store complete snapshots. Mutations are serialized in one server process."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self._lock = RLock()

    def _path(self, session_id: str) -> Path:
        try:
            valid = str(uuid.UUID(session_id)) == session_id
        except ValueError:
            valid = False
        if not valid:
            raise SessionNotFound(session_id)
        return self.directory / f"{session_id}.json"

    def _write(self, record: SessionRecord) -> None:
        path = self._path(record.session_id)
        self.directory.mkdir(parents=True, exist_ok=True)
        data = {
            "session_id": record.session_id,
            "scenario_id": record.scenario_id,
            "mode": record.mode,
            "created_at": record.created_at.isoformat(),
            "ended_at": record.ended_at.isoformat() if record.ended_at else None,
            "scene_context": record.scene_context,
            "context_material": record.context_material,
            "realtime_provider": record.realtime_provider,
            "realtime_model": record.realtime_model,
            "learner_focus": record.learner_focus,
            "messages": record.messages,
            "scoring": record.scoring,
        }
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.directory, delete=False
            ) as temp:
                temp_path = Path(temp.name)
                json.dump(data, temp, ensure_ascii=False, indent=2)
                temp.flush()
                os.fsync(temp.fileno())
            temp_path.replace(path)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)

    def create(
        self,
        scenario_id: str,
        mode: str,
        *,
        opening_reply: str,
        variant_id: str = "",
        scene_context: dict | None = None,
        context_material: dict | None = None,
        realtime_provider: str = "",
        realtime_model: str = "",
        learner_focus: list[dict] | None = None,
    ) -> SessionRecord:
        record = SessionRecord(
            session_id=str(uuid.uuid4()),
            scenario_id=scenario_id,
            mode=mode,
            scene_context=scene_context,
            context_material=context_material,
            realtime_provider=realtime_provider,
            realtime_model=realtime_model,
            learner_focus=list(learner_focus or []),
            messages=[
                _message(
                    "assistant", opening_reply, scenario_id=scenario_id,
                    kind="opening", variant_id=variant_id or None,
                )
            ],
        )
        with self._lock:
            self._write(record)
        return record

    def get(self, session_id: str) -> SessionRecord | None:
        with self._lock:
            try:
                data = json.loads(self._path(session_id).read_text(encoding="utf-8"))
            except (SessionNotFound, FileNotFoundError, UnicodeError, json.JSONDecodeError):
                return None
            if not isinstance(data, dict) or data.get("session_id", session_id) != session_id:
                return None
            mode = data.get("mode")
            messages = data.get("messages")
            return SessionRecord(
                session_id=session_id,
                scenario_id=data.get("scenario_id", ""),
                mode=mode if isinstance(mode, str) and mode in VALID_MODES else "turn",
                created_at=_parse_dt(data.get("created_at")) or datetime.fromtimestamp(0, timezone.utc),
                ended_at=_parse_dt(data.get("ended_at")),
                scene_context=data.get("scene_context"),
                context_material=data.get("context_material"),
                realtime_provider=(
                    data.get("realtime_provider", "")
                    if isinstance(data.get("realtime_provider", ""), str)
                    else ""
                ),
                realtime_model=(
                    data.get("realtime_model", "")
                    if isinstance(data.get("realtime_model", ""), str)
                    else ""
                ),
                learner_focus=(
                    [item for item in data["learner_focus"] if isinstance(item, dict)]
                    if isinstance(data.get("learner_focus"), list)
                    else []
                ),
                messages=[item for item in messages if isinstance(item, dict)]
                if isinstance(messages, list) else [],
                scoring=data.get("scoring"),
            )

    def require_active(self, session_id: str) -> SessionRecord:
        record = self.get(session_id)
        if record is None:
            raise SessionNotFound(session_id)
        if record.ended_at is not None:
            raise SessionEnded(session_id)
        return record

    def commit_turn(
        self,
        session_id: str,
        transcript: str,
        reply: str,
        *,
        mock_asr: bool,
        asr_engine: str,
        mock_llm: bool,
    ) -> None:
        with self._lock:
            record = self.require_active(session_id)
            record.messages.extend([
                _message("user", transcript, mock_asr=mock_asr, asr_engine=asr_engine),
                _message("assistant", reply, mock_llm=mock_llm),
            ])
            self._write(record)

    def end(self, session_id: str) -> SessionRecord:
        with self._lock:
            record = self.get(session_id)
            if record is None:
                raise SessionNotFound(session_id)
            if record.ended_at is None:
                record.ended_at = datetime.now(timezone.utc)
                self._write(record)
            return record

    def save_scoring(self, session_id: str, scoring: dict) -> None:
        with self._lock:
            record = self.get(session_id)
            if record is None:
                raise SessionNotFound(session_id)
            if record.scoring is None:
                record.scoring = scoring
                self._write(record)

    def replace_scoring(self, session_id: str, scoring: dict) -> None:
        with self._lock:
            record = self.get(session_id)
            if record is None:
                raise SessionNotFound(session_id)
            record.scoring = scoring
            self._write(record)

    def delete(self, session_id: str) -> bool:
        with self._lock:
            try:
                self._path(session_id).unlink()
            except (SessionNotFound, FileNotFoundError):
                return False
            return True

    def list_saved_sessions(
        self, limit: int = MAX_LIST_ITEMS, active_only: bool = False
    ) -> list[dict]:
        with self._lock:
            paths = sorted(
                self.directory.glob("*.json"),
                key=lambda path: path.stat().st_mtime_ns,
                reverse=True,
            )
            result = []
            for path in paths:
                if len(result) >= limit:
                    break
                record = self.get(path.stem)
                if record is None or (active_only and record.ended_at is not None):
                    continue
                result.append({
                    "session_id": record.session_id,
                    "scenario_id": record.scenario_id,
                    "mode": record.mode,
                    "created_at": record.created_at.isoformat(),
                    "ended_at": record.ended_at.isoformat() if record.ended_at else "",
                    "turn_count": sum(msg.get("role") == "user" for msg in record.messages),
                    "has_scoring": bool(record.scoring),
                })
            return result


session_store = SessionStore(SESSIONS_DIR)
