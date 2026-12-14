import asyncio
import json
import sqlite3
import time
from datetime import timedelta

import httpx
import pytest

from experiments.realtime import pilot, pilot_a, pilot_budget as budget, pilot_samples


@pytest.fixture
def approved(monkeypatch):
    monkeypatch.setattr(pilot, "active", lambda: True)
    monkeypatch.setattr(pilot_a, "active", lambda: True)
    monkeypatch.setattr(budget, "active", lambda now=None: True)


def test_approval_window():
    assert budget.active(budget.START)
    assert not budget.active(budget.START - timedelta(seconds=1))
    assert budget.active(budget.END - timedelta(seconds=30))
    assert not budget.active(budget.END - timedelta(seconds=29))
    assert not budget.active(budget.END)


def test_expired_approval_never_reads_settings(monkeypatch):
    monkeypatch.setattr(pilot, "active", lambda: False)
    monkeypatch.setattr(pilot, "settings", lambda: pytest.fail("read credentials after expiry"))
    assert pilot.run("G1-01", rates_verified=True)["attempts"] == 0


def test_unsettled_attempt_survives_restart_and_exhaustion(tmp_path):
    path = tmp_path / "ledger.sqlite"
    ledger = budget.Ledger(path)
    ledger.reserve("C", 1, budget.START)
    restarted = budget.Ledger(path)
    restarted.reserve("A", 1, budget.START)
    for route, n in [("C", 1), ("C", 2)]:
        with pytest.raises(ValueError):
            restarted.reserve(route, n, budget.START)
    for currency, amount in [("USD", 1), ("CNY", -1), ("CNY", 2_270_001), ("CNY", 0.2)]:
        with pytest.raises(ValueError):
            ledger.settle("C", 1, currency, amount)
    ledger.settle("C", 1, "CNY", 740_000)
    with pytest.raises(ValueError):
        ledger.reserve("C", 2, budget.START)
    with pytest.raises(ValueError):
        ledger.settle("C", 1, "CNY", 1)


def test_ten_attempts_and_no_cross_currency_spending(tmp_path):
    ledger = budget.Ledger(tmp_path / "ledger.sqlite")
    for route, (currency, cap, hold) in budget.LIMITS.items():
        for n in range(1, 11):
            ledger.reserve(route, n, budget.START)
            ledger.settle(route, n, currency, min(hold, (cap - hold) // 9))
        with pytest.raises(ValueError):
            ledger.reserve(route, 11, budget.START)
        with pytest.raises(ValueError):
            ledger.reserve(route, 1, budget.START)


def test_no_outbound_without_credentials_or_account_checks(approved, tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "ROOT", tmp_path)
    monkeypatch.setattr(pilot, "settings", lambda: {})
    monkeypatch.setattr(pilot, "verified_samples", lambda: pytest.fail("reached dispatch"))
    assert pilot.run("G1-01", rates_verified=True)["attempts"] == 0
    monkeypatch.setattr(pilot, "settings", lambda: {"G1_DASHSCOPE_API_KEY": "test"})
    assert pilot.run("G1-01")["attempts"] == 0
    assert pilot.run()["attempts"] == 0
    with pytest.raises(ValueError):
        pilot.run("other")
    assert not list(tmp_path.iterdir())


def test_only_dedicated_keys_and_safe_hosts(approved, tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "ROOT", tmp_path)
    for name in ("G1_DASHSCOPE_API_KEY", "G1_DASHSCOPE_WORKSPACE_ID", "G1_BOSON_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    (tmp_path / ".env").write_text("LLM_API_KEY=unused\nG1_DASHSCOPE_WORKSPACE_ID=bad.host\n")
    config = pilot.settings()
    assert not config["G1_DASHSCOPE_API_KEY"]
    blockers = pilot.preflight(config, rates_verified=True)
    assert "invalid_workspace" in blockers["A"]
    assert "single_response_ceiling_unverified" in blockers["C"]
    assert "processing_region_unconfirmed" in blockers["B"]
    with pytest.raises(ValueError):
        pilot_a.PilotModels("test", "bad.host", 0)
    error = RuntimeError("no redirects")
    assert pilot_a.DirectSocket.process_redirect(None, error) is error


def test_interrupted_first_attempt_cannot_retry(approved, tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "ROOT", tmp_path)
    monkeypatch.setattr(pilot, "settings", lambda: {
        "G1_DASHSCOPE_API_KEY": "test-only", "G1_DASHSCOPE_WORKSPACE_ID": "ws-demo",
    })
    monkeypatch.setattr(pilot, "verified_samples", lambda: [pilot_samples.Stimulus(1, "normal", b"")])

    def fail(*args):
        raise TimeoutError("private text")

    monkeypatch.setattr(pilot, "first_turn", fail)
    result = pilot.run("G1-01", rates_verified=True)
    assert result["billing_review_required"]
    assert "private" not in json.dumps(result)
    with pytest.raises(ValueError):
        pilot.run("G1-01", rates_verified=True)
    with sqlite3.connect(tmp_path / ".g1-pilot" / "ledger.sqlite") as db:
        assert db.execute("SELECT held,settled FROM attempts").fetchall() == [(100000, None)]


class MockCosyVoice:
    def __init__(self, endpoint, **kwargs):
        assert endpoint.startswith("wss://ws-demo.cn-beijing.maas.aliyuncs.com/")
        assert kwargs["proxy"] is None
        self.sent = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        assert self.sent == ["run-task", "continue-task", "finish-task"]

    async def send(self, raw):
        frame = json.loads(raw)
        self.task = frame["header"]["task_id"]
        self.sent.append(frame["header"]["action"])

    async def recv(self):
        if len(self.sent) == 1:
            event = "task-started"
        elif not hasattr(self, "output"):
            self.output = True
            return b"\x00\x10" * 2400
        else:
            event = "task-finished"
        return json.dumps({"header": {"event": event, "task_id": self.task}})


def test_pilot_fastapi_and_three_stages_with_mock_transport(approved, monkeypatch):
    requests = []

    def respond(request):
        assert request.url.host == "ws-demo.cn-beijing.maas.aliyuncs.com"
        body = json.loads(request.content)
        requests.append(body["model"])
        if body["model"] == pilot_a.LLM:
            assert body["enable_thinking"] is False and body["max_tokens"] == 100
            assert [m["content"] for m in body["messages"]] == [pilot_samples.PROMPT, "private"]
        return httpx.Response(200, json={
            "model": body["model"], "usage": {"prompt_tokens": 12, "completion_tokens": 1},
            "choices": [{"message": {"content": "private"}}],
        })

    client = httpx.AsyncClient
    monkeypatch.setattr(pilot_a.httpx, "AsyncClient", lambda **kw: client(
        transport=httpx.MockTransport(respond), **kw))
    monkeypatch.setattr(pilot_a, "DirectSocket", MockCosyVoice)
    models = pilot_a.PilotModels("test-only", "ws-demo", 0)
    sample = pilot_samples.compose([b"\x00\x10" * 8000] * 15)[0]
    report = pilot.first_turn(sample, models, lambda pcm: time.monotonic())
    assert requests == [pilot_a.ASR, pilot_a.LLM]
    assert models.calls == [pilot_a.ASR, pilot_a.LLM, pilot_a.TTS]
    assert report["trial"]["source"] == "player_estimate"
    assert report["usage"]["tts_output_samples"] == 2400
    assert "private" not in json.dumps(report)
    assert "test-only" not in json.dumps(report)
    with pytest.raises(RuntimeError):
        models._start(pilot_a.TTS)


def test_stage_guards_stop_before_network(approved):
    models = pilot_a.PilotModels("test-only", "", time.monotonic() - 1)
    with pytest.raises(TimeoutError):
        models._start(pilot_a.ASR)
    with pytest.raises(ValueError):
        asyncio.run(models.reply("interview", [{"text": "a" * 4000}]))
    with pytest.raises(ValueError):
        asyncio.run(models.synthesize("z" * 401))
    assert models.calls == []
