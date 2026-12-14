"""G1-03: one explicit invocation, any number of independently recorded trials."""

import asyncio
from contextlib import nullcontext

from websockets.exceptions import ConnectionClosed, InvalidStatus

from .pilot import preflight, record_web_turn, settings
from .pilot_a import PilotModels
from .pilot_budget import Ledger, REPEAT, ROOT, repeat_active, repeat_hold
from .pilot_manual import measure as manual_measure
from .pilot_natural import measure as natural_measure
from .pilot_player import StreamPlayer
from .pilot_samples import verified_samples


async def measure(route, mode, case, values, player, report):
    async with asyncio.timeout(29):
        if mode == "semantic":
            await natural_measure(case, values["G1_BOSON_API_KEY"], player, report)
        else:
            if mode in {"buffered", "pause"}:
                player.buffer_ms = report["buffer_ms"] = 400
            await manual_measure(route, case, values, player, report, local=mode != "manual")


def run_repeat(route, mode, number, *, live=None, rates_verified=False):
    if live not in (None, REPEAT):
        raise ValueError("unexpected approval")
    mode = mode or ("web" if route == "A" else "manual")
    currency, hold = repeat_hold(route, mode, number)
    report = {"approval": REPEAT, "route": route, "mode": mode, "sample": number, "attempts": 0,
              "currency": currency, "hold_per_attempt_micros": hold}
    if not repeat_active():
        return {**report, "blockers": ["outside_approval_window"]}
    values = settings()
    blockers = preflight(values, rates_verified=rates_verified, manual=True)[route]
    if route == "A" and not values.get("G1_DASHSCOPE_WORKSPACE_ID"):
        blockers.append("missing_workspace")
    report["blockers"] = blockers
    if not live or blockers:
        return report

    case = verified_samples()[number - 1]
    report["end_ms"] = case.end_ms
    ledger = Ledger(ROOT / ".g1-pilot" / "ledger.sqlite")
    with ledger.dispatch_lock(), (nullcontext() if route == "A" else StreamPlayer()) as player:
        attempt = ledger.reserve_repeat(route, mode, number)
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
        except TimeoutError:
            report["status"] = "timeout"
        except OSError:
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
        ledger.finish_repeat(attempt, report["status"], usage)
    return report
