import pytest
from fastapi.testclient import TestClient

from backend.app.config import get_settings
from backend.app.main import app


@pytest.fixture(autouse=True)
def _force_mock_asr_for_tests(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests must not call real cloud ASR."""
    monkeypatch.setenv("MOCK_MODE", "true")
    monkeypatch.setenv("ASR_API_KEY", "")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)
