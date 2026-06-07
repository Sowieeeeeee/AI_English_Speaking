import asyncio
import random

import pytest

from backend.app.core.scenario_catalog import get_scenario
from backend.app.core.scenario_variants import ScenarioVariant, get_variant, pick_variant
from backend.app.services import scene_opening


def test_pick_variant_ordering():
    variant = pick_variant("ordering", rng=random.Random(0))
    assert variant is not None
    assert variant.id in {"cafe", "cantonese", "italian", "steakhouse", "sushi"}


def test_get_variant_interview():
    variant = get_variant("interview", "tech_startup")
    assert variant is not None
    assert variant.label_en == "NovaTech Startup"


def test_mock_opening_ordering_italian():
    scenario = get_scenario("ordering")
    variant = get_variant("ordering", "italian")
    assert scenario and variant

    ctx, used_mock = asyncio.run(scene_opening.generate_realtime_opening(scenario, variant))
    assert used_mock is True
    assert ctx["variant_id"] == "italian"
    assert ctx["opening_reply"]
    assert "Bella Pasta" not in ctx["opening_reply"]
    assert "Bella Pasta" in ctx["scene_description"]
    assert ctx["setting_zh"]


@pytest.mark.parametrize(
    "scenario_id,variant_id",
    [
        ("ordering", "steakhouse"),
        ("interview", "finance"),
        ("meeting", "sprint_review"),
    ],
)
def test_mock_opening_all_scenarios(scenario_id: str, variant_id: str):
    scenario = get_scenario(scenario_id)
    variant = get_variant(scenario_id, variant_id)
    assert scenario and variant

    ctx, used_mock = asyncio.run(scene_opening.generate_realtime_opening(scenario, variant))
    assert used_mock is True
    assert ctx["variant_id"] == variant_id
    assert len(ctx["opening_reply"]) > 10
    assert len(ctx["scene_hint"]) > 4
