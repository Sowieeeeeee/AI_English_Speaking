import asyncio
import base64
import json

import httpx
import pytest

from backend.app.services import asr

BASE = "https://ws-demo.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"


@pytest.mark.parametrize("provider", ["auto", "qwen"])
def test_asr_uses_workspace_chat_api(monkeypatch, provider):
    monkeypatch.setenv("MOCK_MODE", "false")
    monkeypatch.setenv("ASR_PROVIDER", provider)
    monkeypatch.setenv("ASR_API_KEY", "test-only")
    monkeypatch.setenv("ASR_BASE_URL", BASE + "/")
    seen = []

    def respond(request):
        seen.append(str(request.url))
        body = json.loads(request.content)
        assert body["model"] == "qwen3-asr-flash"
        assert request.headers["Authorization"] == "Bearer test-only"
        audio = body["messages"][0]["content"][0]["input_audio"]["data"]
        assert audio == "data:audio/wav;base64," + base64.b64encode(b"test").decode()
        return httpx.Response(200, json={"choices": [{"message": {"content": "Hello."}}]})

    client = httpx.AsyncClient
    monkeypatch.setattr(asr.httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(respond), **kw))
    assert asyncio.run(asr.transcribe(b"test", "audio/wav")) == ("Hello.", False, "qwen")
    assert seen == [BASE + "/chat/completions"]


@pytest.mark.parametrize("base", ["", asr.QWEN_COMPAT_BASE, asr.QWEN_COMPAT_BASE + "/"])
def test_legacy_qwen_endpoint(monkeypatch, base):
    monkeypatch.setenv("ASR_PROVIDER", "qwen")
    monkeypatch.setenv("ASR_BASE_URL", base)
    assert asr._qwen_base_url() == asr.QWEN_COMPAT_BASE


@pytest.mark.parametrize("base", [
    BASE.replace("ws-demo", "12345"),
    BASE.replace("https://", "http://"),
    BASE.replace("com/", "com.invalid/"),
    BASE.replace("compatible-mode/v1", "apps/anthropic"),
])
def test_invalid_qwen_base_stops_locally(monkeypatch, base):
    monkeypatch.setenv("ASR_PROVIDER", "qwen")
    monkeypatch.setenv("ASR_BASE_URL", base)
    with pytest.raises(ValueError):
        asr._qwen_base_url()


def test_whisper_provider_unchanged(monkeypatch):
    monkeypatch.setenv("ASR_PROVIDER", "auto")
    monkeypatch.setenv("ASR_BASE_URL", "https://api.example.org/v1")
    assert asr._resolve_provider() == "whisper"


@pytest.mark.parametrize("invalid_key", [BASE, "12345678", "masked****value"])
def test_wrong_key_field_never_makes_a_request(monkeypatch, invalid_key):
    monkeypatch.setenv("MOCK_MODE", "false")
    monkeypatch.setenv("ASR_PROVIDER", "qwen")
    monkeypatch.setenv("ASR_API_KEY", invalid_key)
    monkeypatch.setattr(asr.httpx, "AsyncClient", lambda **kw: pytest.fail("unexpected HTTP client"))
    with pytest.raises(ValueError, match="API key"):
        asyncio.run(asr.transcribe(b"test"))


@pytest.mark.parametrize("status", [400, 200])
def test_bad_provider_response_omits_private_body(monkeypatch, status):
    monkeypatch.setenv("ASR_BASE_URL", BASE)
    client = httpx.AsyncClient
    transport = httpx.MockTransport(lambda request: httpx.Response(status, json={"message": "private input"}))
    monkeypatch.setattr(asr.httpx, "AsyncClient", lambda **kw: client(transport=transport, **kw))
    with pytest.raises(httpx.HTTPStatusError if status == 400 else ValueError) as exc:
        asyncio.run(asr._transcribe_qwen_asr(b"test", "audio/wav", "test-only"))
    assert "private input" not in str(exc.value)
    if status == 400:
        assert "400" in str(exc.value)
