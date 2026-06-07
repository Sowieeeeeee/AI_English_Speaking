import pytest

from backend.app.config import get_settings, resolved_llm_dialogue_model, resolved_llm_scene_model


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_default_dialogue_model_is_turbo(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "")
    monkeypatch.setenv("LLM_DIALOGUE_MODEL", "")
    monkeypatch.setenv("LLM_SCENE_MODEL", "")
    get_settings.cache_clear()
    assert resolved_llm_dialogue_model() == "qwen-turbo"


def test_default_scene_model_is_plus(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "")
    monkeypatch.setenv("LLM_DIALOGUE_MODEL", "")
    monkeypatch.setenv("LLM_SCENE_MODEL", "")
    get_settings.cache_clear()
    assert resolved_llm_scene_model() == "qwen-plus"


def test_models_fallback_to_llm_model(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "my-model")
    monkeypatch.delenv("LLM_DIALOGUE_MODEL", raising=False)
    monkeypatch.delenv("LLM_SCENE_MODEL", raising=False)
    get_settings.cache_clear()
    assert resolved_llm_dialogue_model() == "my-model"
    assert resolved_llm_scene_model() == "my-model"


def test_explicit_dialogue_and_scene_models(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "fallback")
    monkeypatch.setenv("LLM_DIALOGUE_MODEL", "dialogue-model")
    monkeypatch.setenv("LLM_SCENE_MODEL", "scene-model")
    get_settings.cache_clear()
    assert resolved_llm_dialogue_model() == "dialogue-model"
    assert resolved_llm_scene_model() == "scene-model"
