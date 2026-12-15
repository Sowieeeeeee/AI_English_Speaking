"""One explicit invocation per independently recorded pilot trial."""

import asyncio
from contextlib import nullcontext

import httpx
from websockets.exceptions import ConnectionClosed, InvalidStatus

from .pilot import preflight, record_web_turn, settings
from .pilot_a import PilotModels
from .pilot_budget import COMPARE, COMPARE_MODES, Ledger, REPEAT, ROOT, compare_active, repeat_active, repeat_hold
from .pilot_manual import measure as manual_measure
from .pilot_natural import measure as natural_measure
from .pilot_player import StreamPlayer
from .pilot_samples import verified_samples


async def measure(route, mode, case, values, player, report):
    async with asyncio.timeout(29):
        if route == "D":
            from .pilot_omni import measure_omni
            await measure_omni(case, values, player, report)
        elif mode == "semantic":
            await natural_measure(case, values["G1_BOSON_API_KEY"], player, report)
        else:
            if mode in {"buffered", "pause"}:
                player.buffer_ms = report["buffer_ms"] = 400
            if mode == "bounded":
                player.buffer_ms = report["buffer_ms"] = 120
                player.wait_limit_ms = report["wait_limit_ms"] = 80
            await manual_measure(route, case, values, player, report, local=mode != "manual")


def run_repeat(route, mode, number, *, live=None, rates_verified=False):
    mode = mode or ("web" if route == "A" else "manual")
    comparison = (route, mode) in COMPARE_MODES
    approval = COMPARE if comparison else REPEAT
    if live not in (None, approval):
        raise ValueError("unexpected approval")
    currency, hold = repeat_hold(route, mode, number, approval=approval)
    report = {"approval": approval, "route": route, "mode": mode, "sample": number, "attempts": 0,
              "currency": currency, "hold_per_attempt_micros": hold}
    if not (compare_active() if comparison else repeat_active()):
        return {**report, "blockers": ["outside_approval_window"]}
    ledger = Ledger(ROOT / ".g1-pilot" / "ledger.sqlite")
    if comparison and ledger.comparison_pending(route):
        return {**report, "blockers": ["previous_usage_unverified"]}
    values = settings()
    checks = preflight(values, rates_verified=rates_verified, manual=True, approval=approval)
    blockers = checks["C" if route == "D" else route]
    if route == "A" and not values.get("G1_DASHSCOPE_WORKSPACE_ID"):
        blockers.append("missing_workspace")
    report["blockers"] = blockers
    if not live or blockers:
        return report

    case = verified_samples()[number - 1]
    report["end_ms"] = case.end_ms
    audio = mode not in {"web", "transcript"}
    with ledger.dispatch_lock(), (StreamPlayer() if audio else nullcontext()) as player:
        attempt = ledger.reserve_repeat(route, mode, number, approval=approval)
        report.update(attempts=1, attempt=attempt)
        try:
            if route == "A":
                models = PilotModels(values["G1_DASHSCOPE_API_KEY"], values["G1_DASHSCOPE_WORKSPACE_ID"], 0)
                record_web_turn(case, models, report)
                report["status"] = report["trial"]["status"]
            else:
                asyncio.run(measure(route, mode, case, values, player, report))
        except InvalidStatus as exc:
            report.update(status="rejected", http_status=exc.response.status_code)
        except ConnectionClosed:
            report["status"] = "disconnected"
        except (TimeoutError, httpx.TimeoutException):
            report["status"] = "timeout"
        except (OSError, httpx.TransportError):
            report["status"] = "transport_error"
        except Exception:
            report.setdefault("status", "protocol")
        usage = report.get("usage", {}) if route != "A" else {}
        if route != "A":
            try:
                ledger.validate_usage(route, usage.get("input_tokens"), usage.get("output_tokens"))
                report["usage_checked"] = True
            except ValueError:
                report["usage_checked"] = False
        ledger.finish_repeat(attempt, report["status"], usage, approval=approval)
    return report
