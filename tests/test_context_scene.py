import asyncio
import random
from pathlib import Path

from backend.app.core.scenario_catalog import get_scenario
from backend.app.services import context_scene

SAMPLE_RESUME = (Path(__file__).parent / "fixtures" / "sample_resume.txt").read_text(encoding="utf-8")
RF_RESUME = """
Alex Chen — RF Antenna Engineer
Experience: phased-array antennas, mmWave radar modules, satellite payloads.
Skills: RF simulation, antenna tuning, automotive ADAS sensors.
"""


def _material(excerpt: str, context_type: str = "resume", label_zh: str = "简历") -> dict:
    return {
        "context_type": context_type,
        "label_zh": label_zh,
        "filename": "upload.txt",
        "excerpt": excerpt,
        "preview": excerpt[:80],
        "prompt_label": "Use material.",
    }


def test_mock_derive_interview_rf_resume():
    scenario = get_scenario("interview")
    assert scenario
    material = _material(RF_RESUME)
    variant, used_mock = asyncio.run(
        context_scene.derive_variant_from_context(scenario, material)
    )
    assert used_mock is True
    assert variant.id.startswith("upload_")
    assert variant.id in {
        "upload_consumer_electronics",
        "upload_commercial_aerospace",
        "upload_automotive_radar",
    }


def test_mock_derive_meeting_signal_modulation():
    scenario = get_scenario("meeting")
    assert scenario
    material = _material(
        "Graduate seminar on digital signal modulation and OFDM techniques.",
        context_type="slides",
        label_zh="会议材料",
    )
    variant, used_mock = asyncio.run(
        context_scene.derive_variant_from_context(scenario, material)
    )
    assert used_mock is True
    assert variant.id == "upload_academic_seminar"
    assert "学术" in variant.label_zh


def test_mock_derive_interview_rf_is_random_among_options():
    scenario = get_scenario("interview")
    assert scenario
    material = _material(RF_RESUME)
    seen = {
        context_scene._mock_derive_variant(
            scenario,
            material,
            rng=random.Random(seed),
        ).id
        for seed in range(6)
    }
    assert seen == {
        "upload_consumer_electronics",
        "upload_commercial_aerospace",
        "upload_automotive_radar",
    }
