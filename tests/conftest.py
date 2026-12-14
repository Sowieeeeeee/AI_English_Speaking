from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings, get_settings
from backend.app.core.session_store import session_store
from backend.app.main import app


@pytest.fixture(autouse=True)
def _isolate_test_sessions_and_models(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Keep tests away from saved user sessions and cloud credentials."""
    monkeypatch.setattr(session_store, "directory", tmp_path / "sessions")
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.setenv("MOCK_MODE", "true")
    for key in ("ASR_API_KEY", "LLM_API_KEY", "TTS_API_KEY", "OCR_API_KEY"):
        monkeypatch.setenv(key, "")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)
