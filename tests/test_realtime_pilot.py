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
    for name in ("G1_DASHSCOPE_API_KEY", "G1_DASHSCOPE_WORKSPACE_ID", "G1_BOSON_API_KEY", "BosonAI_API_KEY"):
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


def test_boson_settings_support_local_name_without_exposing_key(approved, tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "ROOT", tmp_path)
    for name in ("G1_BOSON_API_KEY", "BosonAI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    (tmp_path / ".env").write_text("BosonAI_API_KEY=local-only\n")
    assert pilot.settings()["G1_BOSON_API_KEY"] == "local-only"
    report = pilot.run()
    assert "local-only" not in json.dumps(report)
    assert report["blockers"]["B"] == ["processing_region_unconfirmed", "cost_ceiling_unverified"]
    monkeypatch.setenv("G1_BOSON_API_KEY", "dedicated")
    assert pilot.settings()["G1_BOSON_API_KEY"] == "dedicated"


def test_asr_verification_counts_toward_shared_limit_and_blocks_replay(tmp_path):
    ledger = budget.Ledger(tmp_path / "ledger.sqlite")
    with pytest.raises(ValueError):
        ledger.reserve("A", 2, budget.START, approval=budget.ASR_CHECK)
    ledger.reserve("A", 1, budget.START)
    ledger.reserve("A", 1, budget.START, approval=budget.FIRST_RETRY)
    for route, n in [("A", 1), ("B", 2), ("C", 2), ("A", 3)]:
        with pytest.raises(ValueError):
            ledger.reserve(route, n, budget.START, approval=budget.ASR_CHECK)
    ledger.reserve("A", 2, budget.START, approval=budget.ASR_CHECK)
    assert ledger.pending("A") == (None, "CNY", 300_000)
    with pytest.raises(ValueError):
        ledger.reserve("A", 2, budget.START, approval=budget.ASR_CHECK)
    with pytest.raises(ValueError):
        ledger.reserve("A", 3, budget.START)
    for approval, n in [(budget.APPROVAL, 1), (budget.FIRST_RETRY, 1), (budget.ASR_CHECK, 2)]:
        ledger.settle("A", n, "CNY", 100_000, approval=approval)
    assert ledger.pending("A") is None
    with pytest.raises(ValueError):
        ledger.reserve("A", 2, budget.START)
    for n in range(3, 10):
        ledger.reserve("A", n, budget.START)
        ledger.settle("A", n, "CNY", 100_000)
    with pytest.raises(ValueError):
        ledger.reserve("A", 10, budget.START)


def test_local_asr_key_requires_explicit_reference(approved, tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "ROOT", tmp_path)
    for name in ("G1_DASHSCOPE_API_KEY", "ASR_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    env = tmp_path / ".env"
    env.write_text("ASR_API_KEY=fake-only\n")
    assert not pilot.settings()["G1_DASHSCOPE_API_KEY"]
    env.write_text("ASR_API_KEY=fake-only\nG1_DASHSCOPE_API_KEY=${ASR_API_KEY}\n")
    assert pilot.settings()["G1_DASHSCOPE_API_KEY"] == "fake-only"
    assert "fake-only" not in json.dumps(pilot.run())


def test_incorrect_key_and_workspace_are_blocked_before_reservation(approved, tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "ROOT", tmp_path)
    url = "https://ws-demo.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"
    monkeypatch.setattr(pilot, "settings", lambda: {
        "G1_DASHSCOPE_API_KEY": url, "G1_DASHSCOPE_WORKSPACE_ID": "12345678",
    })
    result = pilot.run("G1-01", rates_verified=True)
    assert result["attempts"] == 0
    for route in "AC":
        assert {"invalid_workspace", "invalid_beijing_test_key"} <= set(result["blockers"][route])
    assert url not in json.dumps(result)
    assert not list(tmp_path.iterdir())


def test_retry_once_requires_original_hold_and_consumes_one_slot(approved, tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "ROOT", tmp_path)
    monkeypatch.setattr(pilot, "settings", lambda: {
        "G1_DASHSCOPE_API_KEY": "test-only", "G1_DASHSCOPE_WORKSPACE_ID": "ws-demo",
    })
    sample = pilot_samples.Stimulus(1, "normal", b"")
    monkeypatch.setattr(pilot, "verified_samples", lambda: [sample])
    attempts = []

    def fail_once(case, models, player):
        attempts.append((case.number, models.chat, models.tts))
        raise TimeoutError

    monkeypatch.setattr(pilot, "first_turn", fail_once)
    ledger = budget.Ledger(tmp_path / ".g1-pilot" / "ledger.sqlite")
    assert pilot.run("G1-01-R1", rates_verified=True)["attempts"] == 0
    ledger.reserve("A", 1)
    assert pilot.run("G1-01-R1")["attempts"] == 0
    with pytest.raises(ValueError):
        pilot.run("G1-01-R1", rates_verified=True, sample_number=2)
    result = pilot.run("G1-01-R1", rates_verified=True)
    assert result["approval"] == "G1-01-R1" and result["attempts"] == 1
    assert result["status"] == "stopped" and result["billing_review_required"]
    assert result["outstanding"]["A"]["held_micros"] == 200_000
    assert pilot.run("G1-01-R1", rates_verified=True)["attempts"] == 0
    assert pilot.run("G1-01", rates_verified=True, sample_number=2)["attempts"] == 0
    assert attempts == [(1, "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
                         "wss://dashscope.aliyuncs.com/api-ws/v1/inference")]
    ledger.settle("A", 1, "CNY", 100_000, approval="G1-01-R1")
    assert pilot.run("G1-01-R1", rates_verified=True)["attempts"] == 0
    assert ledger.pending("A") == (1, "CNY", 100_000)
    with pytest.raises(ValueError):
        ledger.reserve("A", 2)
    ledger.settle("A", 1, "CNY", 0)
    for n in range(2, 10):
        ledger.reserve("A", n)
        ledger.settle("A", n, "CNY", 0)
    with pytest.raises(ValueError):
        ledger.reserve("A", 10)


def test_retry_reservation_scope_and_budget(tmp_path, monkeypatch):
    ledger = budget.Ledger(tmp_path / "ledger.sqlite")
    retry = "G1-01-R1"
    with pytest.raises(ValueError):
        ledger.reserve("A", 1, budget.START, approval=retry)
    ledger.reserve("A", 1, budget.START)
    for route, n, when in [("B", 1, budget.START), ("C", 1, budget.START),
                           ("A", 2, budget.START), ("A", 1, budget.END)]:
        with pytest.raises(ValueError):
            ledger.reserve(route, n, when, approval=retry)
    monkeypatch.setitem(budget.LIMITS, "A", ("CNY", 199_999, 100_000))
    with pytest.raises(ValueError):
        ledger.reserve("A", 1, budget.START, approval=retry)
    assert ledger.pending("A") == (1, "CNY", 100_000)
    monkeypatch.setitem(budget.LIMITS, "A", ("CNY", 200_000, 100_000))
    ledger.reserve("A", 1, budget.START, approval=retry)
    with pytest.raises(ValueError):
        budget.Ledger(ledger.path).reserve("A", 1, budget.START, approval=retry)
    ledger.settle("A", 1, "CNY", 1)
    ledger.settle("A", 1, "CNY", 100_000, approval=retry)
    with pytest.raises(ValueError):
        ledger.reserve("A", 2, budget.START)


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
    rerun = pilot.run("G1-01", rates_verified=True)
    assert rerun["attempts"] == 0
    assert rerun["blockers"]["A"] == ["billing_review_required"]
    assert rerun["outstanding"]["A"] == {"sample": 1, "currency": "CNY", "held_micros": 100000}
    with sqlite3.connect(tmp_path / ".g1-pilot" / "ledger.sqlite") as db:
        assert db.execute("SELECT held,settled FROM attempts").fetchall() == [(100000, None)]


def test_next_case_requires_review_and_never_resends_the_failed_sample(approved, tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "ROOT", tmp_path)
    monkeypatch.setattr(pilot, "settings", lambda: {
        "G1_DASHSCOPE_API_KEY": "test-only", "G1_DASHSCOPE_WORKSPACE_ID": "ws-demo",
    })
    cases = pilot_samples.compose([b"\x00\x10" * 8000] * 15)
    monkeypatch.setattr(pilot, "verified_samples", lambda: cases)
    requested = []
    monkeypatch.setattr(pilot, "first_turn", lambda sample, *_: requested.append(sample.number) or {})
    ledger = budget.Ledger(tmp_path / ".g1-pilot" / "ledger.sqlite")
    ledger.reserve("A", 1)
    assert pilot.run("G1-01", rates_verified=True, sample_number=2)["attempts"] == 0
    ledger.settle("A", 1, "CNY", 0)
    with pytest.raises(ValueError):
        pilot.run("G1-01", rates_verified=True, sample_number=1)
    with pytest.raises(ValueError):
        pilot.run("G1-01", rates_verified=True, sample_number=3)
    assert pilot.run("G1-01", rates_verified=True, sample_number=2)["attempts"] == 1
    assert requested == [2]


def test_numeric_workspace_hint_does_not_disclose_the_label(approved, tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "ROOT", tmp_path)
    monkeypatch.setattr(pilot, "settings", lambda: {"G1_DASHSCOPE_WORKSPACE_ID": "12345678"})
    result = pilot.run()
    assert result["notice"] == "compare_numeric_workspace_to_beijing_api_host"
    assert "12345678" not in json.dumps(result)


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
            "model": body["model"], "usage": {"prompt_tokens": 12, "completion_tokens": 1, "seconds": 2},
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
    assert all(stage["status"] == "ok" for stage in models.stages.values())
    assert all(stage["elapsed_ms"] >= 0 for stage in models.stages.values())
    assert report["trial"]["source"] == "player_estimate"
    assert report["usage"]["tts_output_samples"] == 2400
    assert report["usage"][pilot_a.ASR + ".seconds"] == 2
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


def test_pilot_timeout_has_no_http_status_or_second_call(approved, monkeypatch):
    requests = []

    def slow_request(request):
        requests.append(request.url.host)
        raise httpx.ReadTimeout("private text")

    client = httpx.AsyncClient
    monkeypatch.setattr(pilot_a.httpx, "AsyncClient", lambda **kw: client(
        transport=httpx.MockTransport(slow_request), **kw))
    models = pilot_a.PilotModels("test-only", "", time.monotonic() + 8)
    with pytest.raises(httpx.ReadTimeout):
        asyncio.run(models._post(pilot_a.ASR, {}))
    assert requests == ["dashscope.aliyuncs.com"]
    stats = models.stages[pilot_a.ASR]
    assert stats["status"] == "timeout"
    assert set(stats) == {"elapsed_ms", "status"}


def test_failed_response_omits_provider_message_and_headers(approved, monkeypatch):
    def refused(request):
        return httpx.Response(400, json={"error": {
            "code": "InvalidParameter", "message": "private error", "request_id": "private",
        }})

    client = httpx.AsyncClient
    monkeypatch.setattr(pilot_a.httpx, "AsyncClient", lambda **kw: client(
        transport=httpx.MockTransport(refused), **kw))
    models = pilot_a.PilotModels("test-only", "ws-demo", time.monotonic() + 8)
    with pytest.raises(ValueError):
        asyncio.run(models._post(pilot_a.ASR, {}))
    stats = models.stages[pilot_a.ASR]
    assert stats["status"] == "refused" and stats["http_status"] == 400
    assert stats["provider_code"] == "InvalidParameter"
    assert set(stats) == {"elapsed_ms", "status", "http_status", "provider_code"}
    assert "private" not in json.dumps(stats)


@pytest.mark.parametrize("body,expected", [
    ({"code": "InvalidApiKey"}, "InvalidApiKey"),
    ({"error_code": "AccessDenied"}, "AccessDenied"),
    ({"error": {"type": "invalid_request_error", "code": "personal-data"}}, "invalid_request_error"),
    ({"code": "private", "error": {"code": ["private"]}}, "unclassified"),
    ("private", "unclassified"),
])
def test_only_known_codes_can_be_serialized(body, expected):
    assert pilot_a.safe_code(body) == expected
