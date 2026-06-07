"""Generate immersive scene_context from user-written custom scene descriptions."""

import json
import re

import httpx

from backend.app.config import PROJECT_ROOT, get_settings, resolved_llm_scene_model
from backend.app.core.context_excerpt import scene_excerpt
from backend.app.core.scenario_catalog import ScenarioConfig, get_scenario
from backend.app.services.llm import QWEN_CHAT_BASE, _effective_llm_key
from backend.app.services.scene_opening import compose_scene_description

PROMPTS_DIR = PROJECT_ROOT / "backend" / "app" / "prompts"
MAX_DESCRIPTION_CHARS = 500
MIN_DESCRIPTION_CHARS = 8

MOCK_AIRPORT = {
    "variant_id": "custom_user",
    "label_en": "Heathrow Airport Information Desk",
    "label_zh": "机场问讯处",
    "setting": "a busy international airport information counter",
    "setting_zh": "繁忙的国际机场问讯柜台。你需要用英语询问登机口或转机信息。",
    "role_label": "Ground Staff",
    "user_role_hint": "Traveler",
    "opening_reply": "Hello! How can I help you today?",
    "scene_hint": "State your flight and destination politely.",
    "practice_hint": "Clearly explain your flight and question in English.",
}

MOCK_HOTEL = {
    "variant_id": "custom_user",
    "label_en": "Hotel Front Desk",
    "label_zh": "酒店前台",
    "setting": "a hotel reception desk during check-in",
    "setting_zh": "酒店前台办理入住。练习预订确认、房型与设施咨询。",
    "role_label": "Receptionist",
    "user_role_hint": "Guest",
    "opening_reply": "Good evening! Do you have a reservation with us?",
    "scene_hint": "Give your name and reservation details.",
    "practice_hint": "Complete the check-in conversation naturally.",
}

MOCK_GENERIC = {
    "variant_id": "custom_user",
    "label_en": "Custom Practice Scene",
    "label_zh": "自定义练习场景",
    "setting": "the situation described by the learner",
    "setting_zh": "根据你的描述生成的英语对话场景。请用英语自然交流。",
    "role_label": "Conversation Partner",
    "user_role_hint": "You",
    "opening_reply": "Thanks for joining. What would you like to explore first?",
    "scene_hint": "Start speaking naturally in English.",
    "practice_hint": "Stay in your described situation and speak in English.",
}


def validate_description(description: str) -> str:
    cleaned = (description or "").strip()
    if len(cleaned) < MIN_DESCRIPTION_CHARS:
        raise ValueError(
            f"Scene description too short (min {MIN_DESCRIPTION_CHARS} characters)."
        )
    if len(cleaned) > MAX_DESCRIPTION_CHARS:
        return cleaned[:MAX_DESCRIPTION_CHARS]
    return cleaned


def _load_custom_scene_prompt() -> str:
    path = PROMPTS_DIR / "custom_scene.txt"
    if path.is_file():
        return path.read_text(encoding="utf-8").strip()
    return "Generate custom scene JSON from user description."


def _parse_custom_scene_json(raw: str) -> dict[str, str]:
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
    opening = (data.get("opening_reply") or "").strip()
    if not opening:
        raise ValueError("opening_reply missing from custom scene JSON")
    return {
        "variant_id": (data.get("variant_id") or "custom_user").strip(),
        "label_en": (data.get("label_en") or "Custom Scene").strip(),
        "label_zh": (data.get("label_zh") or "自定义场景").strip(),
        "setting": (data.get("setting") or "").strip(),
        "setting_zh": (data.get("setting_zh") or "").strip(),
        "role_label": (data.get("role_label") or "Assistant").strip(),
        "user_role_hint": (data.get("user_role_hint") or "You").strip(),
        "opening_reply": opening,
        "scene_hint": (
            data.get("scene_hint") or data.get("scene_hint_zh") or ""
        ).strip(),
        "practice_hint": (data.get("practice_hint") or "").strip(),
    }


def _mock_custom_scene(
    description: str,
    ai_role: str = "",
    user_role: str = "",
) -> dict[str, str]:
    text = description.lower()
    if any(k in text for k in ("airport", "flight", "gate", "登机", "机场", "航班")):
        parsed = dict(MOCK_AIRPORT)
    elif any(k in text for k in ("hotel", "check-in", "reception", "酒店", "入住", "前台")):
        parsed = dict(MOCK_HOTEL)
    else:
        parsed = dict(MOCK_GENERIC)
        parsed["setting"] = parsed.get("setting") or f"Custom scene: {description[:120]}"
        parsed["setting_zh"] = parsed["setting"]
    if ai_role.strip():
        parsed["role_label"] = ai_role.strip()
    if user_role.strip():
        parsed["user_role_hint"] = user_role.strip()
    return parsed


def _build_scene_context(
    scenario: ScenarioConfig,
    parsed: dict[str, str],
    user_description: str,
) -> dict:
    practice_hint = parsed.get("practice_hint") or scenario.practice_hint
    scene_hint = parsed.get("scene_hint") or ""
    from backend.app.core.scenario_variants import ScenarioVariant

    variant = ScenarioVariant(
        parsed.get("variant_id", "custom_user"),
        parsed.get("label_en", "Custom Scene"),
        parsed.get("label_zh", "自定义场景"),
        parsed.get("setting", user_description),
        parsed.get("setting_zh", user_description),
    )
    scene_description = compose_scene_description(
        variant,
        scene_hint=scene_hint,
        practice_hint=practice_hint,
    )
    user_line = f"Your description: {user_description}"
    if user_line not in scene_description:
        scene_description = f"{user_line}\n{scene_description}"

    return {
        "variant_id": variant.id,
        "variant_label_en": variant.label_en,
        "variant_label_zh": variant.label_zh,
        "setting": variant.setting,
        "setting_zh": variant.setting_zh,
        "scene_hint": scene_hint,
        "scene_description": scene_description,
        "opening_reply": parsed["opening_reply"],
        "role_label": parsed.get("role_label") or scenario.role_label,
        "user_role_hint": parsed.get("user_role_hint") or "You",
        "practice_hint": practice_hint,
        "user_scene_description": user_description,
        "is_custom": True,
    }


async def generate_from_description(
    description: str,
    *,
    ai_role: str = "",
    user_role: str = "",
    context_material: dict | None = None,
) -> tuple[dict, bool]:
    """
    Build scene_context for a custom scenario.
    Returns (scene_context, used_mock).
    """
    scenario = get_scenario("custom")
    if scenario is None:
        raise ValueError("Custom scenario not configured in catalog.")

    user_description = validate_description(description)
    api_key = _effective_llm_key()
    if not api_key:
        parsed = _mock_custom_scene(user_description, ai_role, user_role)
        return _build_scene_context(scenario, parsed, user_description), True

    settings = get_settings()
    base_url = (settings.llm_base_url or QWEN_CHAT_BASE).rstrip("/")
    url = f"{base_url}/chat/completions"
    model = resolved_llm_scene_model()

    user_prompt = f"Learner scene description:\n{user_description}\n"
    if ai_role.strip():
        user_prompt += f"\nAI should play: {ai_role.strip()}"
    if user_role.strip():
        user_prompt += f"\nLearner plays: {user_role.strip()}"
    excerpt = scene_excerpt(context_material)
    if excerpt:
        user_prompt += (
            "\n\nOptional reference material "
            "(use for specific facts; keep the learner's scene framing primary):\n"
            f"{excerpt}\n"
        )

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": _load_custom_scene_prompt()},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.7,
        "max_tokens": 400,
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
            parsed = _mock_custom_scene(user_description, ai_role, user_role)
            return _build_scene_context(scenario, parsed, user_description), True
        body = response.json()

    try:
        content = body["choices"][0]["message"]["content"]
        parsed = _parse_custom_scene_json(content)
        if ai_role.strip():
            parsed["role_label"] = ai_role.strip()
        if user_role.strip():
            parsed["user_role_hint"] = user_role.strip()
    except (KeyError, IndexError, TypeError, json.JSONDecodeError, ValueError):
        parsed = _mock_custom_scene(user_description, ai_role, user_role)
        return _build_scene_context(scenario, parsed, user_description), True

    return _build_scene_context(scenario, parsed, user_description), False
