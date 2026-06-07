"""Derive a material-specific sub-scenario that replaces random variant selection."""

import json
import random
import re

import httpx

from backend.app.config import PROJECT_ROOT, get_settings, resolved_llm_scene_model
from backend.app.core.context_excerpt import scene_excerpt
from backend.app.core.scenario_catalog import ScenarioConfig
from backend.app.core.scenario_variants import ScenarioVariant, pick_variant
from backend.app.services.llm import QWEN_CHAT_BASE, _effective_llm_key

PROMPTS_DIR = PROJECT_ROOT / "backend" / "app" / "prompts"

MOCK_INTERVIEW_RF: list[ScenarioVariant] = [
    ScenarioVariant(
        "upload_consumer_electronics",
        "Aurora Consumer Electronics",
        "消费电子公司",
        "a consumer electronics company hiring RF and antenna engineers",
        "一家消费电子公司，招聘射频与天线工程师。面试将围绕你的硬件与射频项目经历展开。",
    ),
    ScenarioVariant(
        "upload_commercial_aerospace",
        "Stellar Aerospace Systems",
        "商业航天公司",
        "a commercial aerospace firm developing satellite and radar payloads",
        "一家商业航天公司，从事卫星与雷达载荷研发。请结合你的航天或射频背景回答。",
    ),
    ScenarioVariant(
        "upload_automotive_radar",
        "RoadSense Automotive",
        "车载雷达公司",
        "an automotive supplier building mmWave radar for ADAS systems",
        "一家车载雷达供应商，研发 ADAS 毫米波雷达。可谈天线设计、信号处理与量产经验。",
    ),
]

MOCK_MEETING_ACADEMIC = ScenarioVariant(
    "upload_academic_seminar",
    "Graduate Research Seminar",
    "学术研讨会",
    "an academic seminar where researchers discuss signal processing and modulation topics",
    "一场学术研讨会，围绕信号处理与调制等议题展开讨论。请用英语介绍进展并回应提问。",
)

MOCK_MEETING_TECH = ScenarioVariant(
    "upload_technical_review",
    "Technical Design Review",
    "技术评审会",
    "a technical review meeting focused on engineering design decisions",
    "一场技术评审会，讨论工程设计细节与方案取舍。请说明你的结论与依据。",
)

RF_KEYWORDS = ("rf", "antenna", "radar", "microwave", "毫米波", "天线", "射频", "雷达")
ACADEMIC_KEYWORDS = (
    "modulation",
    "signal",
    "research",
    "seminar",
    "paper",
    "thesis",
    "调制",
    "信号",
    "学术",
    "研究",
    "论文",
)


def _load_derivation_prompt() -> str:
    path = PROMPTS_DIR / "context_scene_derivation.txt"
    if path.is_file():
        return path.read_text(encoding="utf-8").strip()
    return "Derive upload_* sub-scenario JSON from uploaded material."


def _scenario_derivation_hint(scenario: ScenarioConfig, context_type: str) -> str:
    if scenario.id == "interview":
        return (
            "Resume uploaded. Pick ONE employer that matches the candidate's field "
            "(e.g. RF/antenna → consumer electronics OR commercial aerospace OR automotive radar)."
        )
    if scenario.id == "meeting":
        return (
            "Meeting materials uploaded. Infer the meeting type from the document topic "
            "(e.g. signal modulation → academic seminar / paper discussion)."
        )
    if scenario.id == "ordering":
        return "Menu uploaded. Infer restaurant type and cuisine from the menu content."
    return f"Material type: {context_type}. Tailor the sub-scenario to the upload."


def _parse_derivation_json(raw: str) -> dict[str, str]:
    text = raw.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            text = text[start : end + 1]

    data = json.loads(text)
    variant_id = (data.get("variant_id") or "").strip()
    label_en = (data.get("label_en") or "").strip()
    label_zh = (data.get("label_zh") or "").strip()
    setting = (data.get("setting") or "").strip()
    setting_zh = (data.get("setting_zh") or "").strip()
    if not variant_id or not label_en or not setting_zh:
        raise ValueError("Incomplete sub-scenario JSON from LLM")
    if not variant_id.startswith("upload_"):
        variant_id = f"upload_{variant_id}"
    return {
        "variant_id": variant_id,
        "label_en": label_en,
        "label_zh": label_zh or label_en,
        "setting": setting or label_en,
        "setting_zh": setting_zh,
    }


def _variant_from_parsed(parsed: dict[str, str]) -> ScenarioVariant:
    return ScenarioVariant(
        parsed["variant_id"],
        parsed["label_en"],
        parsed["label_zh"],
        parsed["setting"],
        parsed["setting_zh"],
    )


def _mock_derive_variant(
    scenario: ScenarioConfig,
    context_material: dict,
    rng: random.Random | None = None,
) -> ScenarioVariant:
    excerpt = (context_material.get("excerpt") or "").lower()
    picker = rng or random

    if scenario.id == "interview":
        if any(k in excerpt for k in RF_KEYWORDS):
            return picker.choice(MOCK_INTERVIEW_RF)
        return ScenarioVariant(
            "upload_tech_company",
            "Northline Technologies",
            "科技公司",
            "a technology company hiring engineers aligned with the candidate's background",
            "一家与候选人背景匹配的科技公司。面试将围绕简历中的项目与技能提问。",
        )

    if scenario.id == "meeting":
        if any(k in excerpt for k in ACADEMIC_KEYWORDS):
            return MOCK_MEETING_ACADEMIC
        return MOCK_MEETING_TECH

    if scenario.id == "ordering":
        if any(k in excerpt for k in ("sushi", "寿司", "nigiri")):
            return ScenarioVariant(
                "upload_sushi",
                "Harbor Sushi Bar",
                "寿司吧",
                "a Japanese sushi restaurant matching the uploaded menu",
                "一家日式寿司餐厅，菜单来自你上传的材料。请按菜单点餐。",
            )
        if any(k in excerpt for k in ("steak", "牛排", "ribeye")):
            return ScenarioVariant(
                "upload_steakhouse",
                "Prime & Flame Steakhouse",
                "牛排馆",
                "a steakhouse matching the uploaded menu",
                "一家牛排馆，菜单来自你上传的材料。可询问熟度与配菜。",
            )
        return ScenarioVariant(
            "upload_restaurant",
            "The Uploaded Menu Restaurant",
            "餐厅",
            "a restaurant whose menu was provided by the learner",
            "餐厅类型与菜品由你上传的菜单决定。请用英语点餐。",
        )

    fallback = pick_variant(scenario.id, rng=picker)
    if fallback:
        return ScenarioVariant(
            f"upload_{fallback.id}",
            fallback.label_en,
            fallback.label_zh,
            fallback.setting,
            fallback.setting_zh,
        )
    return ScenarioVariant(
        "upload_custom",
        "Custom Practice Setting",
        "定制场景",
        "a practice setting tailored to the uploaded material",
        "根据上传材料定制的练习场景。",
    )


async def derive_variant_from_context(
    scenario: ScenarioConfig,
    context_material: dict,
) -> tuple[ScenarioVariant, bool]:
    """
    Build a sub-scenario from uploaded material, replacing random pick_variant.
    Returns (variant, used_mock).
    """
    api_key = _effective_llm_key()
    if not api_key:
        return _mock_derive_variant(scenario, context_material), True

    settings = get_settings()
    base_url = (settings.llm_base_url or QWEN_CHAT_BASE).rstrip("/")
    url = f"{base_url}/chat/completions"
    model = resolved_llm_scene_model()

    excerpt = scene_excerpt(context_material)
    user_prompt = (
        f"Base scenario: {scenario.name}\n"
        f"Assistant role: {scenario.role_label}\n"
        f"Uploaded material type: {context_material.get('label_zh', '')} "
        f"({context_material.get('filename', '')})\n"
        f"{_scenario_derivation_hint(scenario, context_material.get('context_type', ''))}\n\n"
        f"Material excerpt:\n{excerpt}"
    )

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": _load_derivation_prompt()},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.8,
        "max_tokens": 280,
    }

    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.post(
            url,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
        )
        if response.is_error:
            return _mock_derive_variant(scenario, context_material), True
        body = response.json()

    try:
        content = body["choices"][0]["message"]["content"]
        parsed = _parse_derivation_json(content)
        return _variant_from_parsed(parsed), False
    except (KeyError, IndexError, TypeError, json.JSONDecodeError, ValueError):
        return _mock_derive_variant(scenario, context_material), True
