import json
import logging
import random
import re
from pathlib import Path

import httpx

from backend.app.config import PROJECT_ROOT, get_settings
from backend.app.core.knowledge_points import knowledge_point_label, normalize_knowledge_point
from backend.app.services.llm import QWEN_CHAT_BASE

logger = logging.getLogger(__name__)

PROMPTS_DIR = PROJECT_ROOT / "backend" / "app" / "prompts"
_HAN_RE = re.compile(r"[一-鿿㐀-䶿]")

MOCK_FEEDBACKS = [
    "Try to use more varied vocabulary in your responses.",
    "Good job! Pay attention to verb tenses next time.",
    "Nice response. Consider adding more detail to your answers.",
    "Well done! Work on smoother transitions between ideas.",
    "Keep practicing! Try to elaborate a bit more on your points.",
    "Solid answer. Experiment with more complex sentence structures.",
    "Great effort! Make sure your subject-verb agreement is consistent.",
    "Good flow. Try using connecting words to link your ideas.",
]

MOCK_CORRECTIONS = [
    "I have been working here for three years.",
    "She doesn't like the proposed solution.",
    "If I had more time, I would explain further.",
    "The meeting was scheduled for Monday morning.",
    "Could you tell me more about that experience?",
]

MOCK_KEYWORDS: dict[str, list[str]] = {
    "interview": ["experience", "challenge", "leadership", "teamwork", "strength", "achievement", "collaboration"],
    "ordering": ["order", "menu", "recommendation", "appetizer", "beverage", "dessert", "special"],
    "meeting": ["deadline", "update", "priority", "blocker", "milestone", "feedback", "agenda"],
    "custom": ["practice", "improve", "express", "describe", "explain", "suggest", "discuss"],
}

MOCK_SUMMARIES = [
    "Great practice session! You expressed yourself clearly and stayed on topic throughout the conversation. Your responses are becoming more natural. Keep practicing and you'll see even more improvement!",
    "Well done today! You handled the conversation with confidence and showed good vocabulary range. Try to work on making your answers flow more smoothly. You're making real progress—keep it up!",
    "Nice work in this session! Your relevance to the questions was strong, and you showed good comprehension. A bit more variety in sentence structure would take you to the next level. Overall, you're on the right track!",
]


def _has_chinese(text: str) -> bool:
    return bool(_HAN_RE.search(text))


def _effective_llm_key() -> str:
    settings = get_settings()
    return (settings.llm_api_key or settings.asr_api_key or "").strip()


def _load_scoring_prompt() -> str:
    path = PROMPTS_DIR / "scoring.txt"
    if path.is_file():
        return path.read_text(encoding="utf-8").strip()
    return "You are an English speaking evaluator. Score each user turn for grammar, fluency, relevance, and vocabulary (1-10 each) and provide a short feedback."


def _user_turns_from_transcript(transcript: list[dict]) -> list[dict]:
    """Extract user turns with their index in the original transcript."""
    user_turns: list[dict] = []
    for idx, turn in enumerate(transcript):
        if turn.get("role") == "user" and turn.get("text", "").strip():
            user_turns.append({"turn_index": idx, "text": turn["text"].strip()})
    return user_turns


def _verified_suggestion(item: dict, text_by_index: dict[int, str]) -> dict | None:
    """Keep a suggestion only when it quotes a real learner turn verbatim."""
    raw_index = item.get("turn_index")
    if isinstance(raw_index, bool) or not isinstance(raw_index, int):
        return None
    learner_text = text_by_index.get(raw_index)
    if not learner_text:
        return None
    wrong = item.get("wrong_span")
    suggested = item.get("suggested_span")
    if not isinstance(wrong, str) or not isinstance(suggested, str):
        return None
    wrong = wrong.strip()
    suggested = suggested.strip()
    if not wrong or not suggested or wrong == suggested:
        return None
    if wrong not in learner_text:
        return None
    point = normalize_knowledge_point(item.get("knowledge_point"))
    return {
        "turn_index": raw_index,
        "knowledge_point": point,
        "knowledge_point_label": knowledge_point_label(point),
        "wrong_span": wrong,
        "suggested_span": suggested,
    }


def _mock_scoring(user_turns: list[dict], scenario_id: str) -> dict:
    """Generate plausible mock scores without calling LLM."""
    scored_turns: list[dict] = []
    for ut in user_turns:
        has_ch = _has_chinese(ut["text"])
        grammar = random.randint(1, 3) if has_ch else random.randint(6, 9)
        fluency = random.randint(5, 9)
        relevance = random.randint(6, 10)
        vocabulary = random.randint(5, 9)
        overall = random.randint(1, 3) if has_ch else round((grammar + fluency + relevance + vocabulary) / 4)
        turn: dict = {
            "turn_index": ut["turn_index"],
            "grammar": grammar,
            "fluency": fluency,
            "relevance": relevance,
            "vocabulary": vocabulary,
            "overall": overall,
            "feedback": "Avoid mixing Chinese with English. Express entirely in English."
            if has_ch
            else random.choice(MOCK_FEEDBACKS),
            "correction": "",
            "has_chinese": has_ch,
        }
        if grammar < 6 and not has_ch:
            turn["correction"] = random.choice(MOCK_CORRECTIONS)
        scored_turns.append(turn)

    kw = MOCK_KEYWORDS.get(scenario_id, MOCK_KEYWORDS["custom"])
    return {
        "status": "mock",
        "error": "",
        "scored_at": "",
        "mock": True,
        "turns": scored_turns,
        "summary_audio_text": random.choice(MOCK_SUMMARIES),
        "keywords": random.sample(kw, min(6, len(kw))),
    }


async def _llm_scoring(user_turns: list[dict], scenario_id: str) -> dict:
    """Call LLM to score user turns. Falls back to mock on failure."""
    from datetime import datetime, timezone

    api_key = _effective_llm_key()
    settings = get_settings()
    base_url = (settings.llm_base_url or QWEN_CHAT_BASE).rstrip("/")
    url = f"{base_url}/chat/completions"

    # Build a compact conversation for the LLM to score
    conversation_text = ""
    for ut in user_turns:
        conversation_text += f"Turn {ut['turn_index']} (user): {ut['text']}\n"

    system_prompt = _load_scoring_prompt()
    user_prompt = (
        f"Score the following conversation turns. "
        f"Scenario: {scenario_id}.\n\n{conversation_text}\n"
        f"Return ONLY a JSON array with one score object per turn."
    )

    payload = {
        "model": settings.llm_model or "qwen-plus",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.3,
        "max_tokens": 350 * max(len(user_turns), 1),
    }

    try:
        async with httpx.AsyncClient(timeout=90.0) as client:
            response = await client.post(
                url,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            if response.is_error:
                preview = response.text[:300]
                logger.warning("LLM scoring error %s: %s", response.status_code, preview)
                return {
                    "status": "failed",
                    "error": f"LLM HTTP {response.status_code}",
                    "scored_at": datetime.now(timezone.utc).isoformat(),
                    "mock": False,
                    "turns": [],
                    "summary_audio_text": "",
                    "keywords": [],
                }

            body = response.json()
            content = body["choices"][0]["message"]["content"]
            items = _parse_scoring_json(content, user_turns)

    except Exception as exc:
        logger.warning("LLM scoring failed, using mock: %s", exc)
        return {
            "status": "failed",
            "error": "LLM scoring failed",
            "scored_at": datetime.now(timezone.utc).isoformat(),
            "mock": False,
            "turns": [],
            "summary_audio_text": "",
            "keywords": [],
        }

    # Separate turn scores from summary object
    turns: list[dict] = []
    summary_audio_text = ""
    keywords: list[str] = []
    text_by_index = {ut["turn_index"]: ut["text"] for ut in user_turns}
    suggestions: dict[int, dict] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        verified = _verified_suggestion(item, text_by_index)
        if verified is not None:
            suggestions[verified["turn_index"]] = verified

    for i, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        if "summary_audio_text" in item:
            summary_audio_text = item.get("summary_audio_text", "")
            keywords = item.get("keywords", [])
            continue
        if i >= len(user_turns):
            continue
        positional_turn = user_turns[i]
        raw_turn_index = item.get("turn_index")
        if (
            isinstance(raw_turn_index, bool)
            or not isinstance(raw_turn_index, int)
            or raw_turn_index not in text_by_index
        ):
            turn_index = positional_turn["turn_index"]
        else:
            turn_index = raw_turn_index
        learner_text = text_by_index.get(turn_index, positional_turn["text"])
        item["turn_index"] = turn_index
        item.setdefault("correction", "")
        item["has_chinese"] = _has_chinese(learner_text)
        if item["has_chinese"]:
            item["grammar"] = min(item.get("grammar", 3), 3)
            item["overall"] = min(item.get("overall", 3), 3)
        for field in ("knowledge_point", "knowledge_point_label", "wrong_span", "suggested_span"):
            item.pop(field, None)
        verified = suggestions.get(item["turn_index"])
        if verified is not None:
            item.update(verified)
        turns.append(item)

    return {
        "status": "completed",
        "error": "",
        "scored_at": datetime.now(timezone.utc).isoformat(),
        "mock": False,
        "turns": turns,
        "summary_audio_text": summary_audio_text,
        "keywords": keywords,
    }


def _parse_scoring_json(content: str, user_turns: list[dict]) -> list[dict]:
    """Extract JSON array from LLM response, with fallback."""
    # Try direct parse first
    try:
        data = json.loads(content.strip())
        if isinstance(data, list):
            return data
        if isinstance(data, dict) and "turns" in data:
            return data["turns"]
    except json.JSONDecodeError:
        pass

    # Try to extract JSON array from markdown code block
    match = re.search(r"```(?:json)?\s*([\s\S]*?)```", content)
    if match:
        try:
            data = json.loads(match.group(1).strip())
            if isinstance(data, list):
                return data
        except json.JSONDecodeError:
            pass

    # Try to find any JSON array in the content
    match = re.search(r"\[[\s\S]*\]", content)
    if match:
        try:
            data = json.loads(match.group(0))
            if isinstance(data, list):
                return data
        except json.JSONDecodeError:
            pass

    # Last resort: return empty and let caller fall back to mock
    raise ValueError(f"Could not parse scoring JSON from LLM response: {content[:200]}")


def score_session_sync(transcript: list[dict], scenario_id: str) -> dict:
    """Synchronous wrapper for scoring — used in non-async contexts (end session)."""
    import asyncio

    return asyncio.run(_score_session(transcript, scenario_id))


async def _score_session(transcript: list[dict], scenario_id: str) -> dict:
    from datetime import datetime, timezone

    user_turns = _user_turns_from_transcript(transcript)
    if not user_turns:
        return {
            "status": "completed",
            "error": "",
            "scored_at": datetime.now(timezone.utc).isoformat(),
            "mock": True,
            "turns": [],
            "summary_audio_text": "",
            "keywords": [],
        }

    api_key = _effective_llm_key()
    if not api_key and get_settings().mock_mode:
        result = _mock_scoring(user_turns, scenario_id)
        result["scored_at"] = datetime.now(timezone.utc).isoformat()
        return result

    if not api_key:
        return {
            "status": "unavailable",
            "error": "No scoring model is configured",
            "scored_at": datetime.now(timezone.utc).isoformat(),
            "mock": False,
            "turns": [],
            "summary_audio_text": "",
            "keywords": [],
        }

    return await _llm_scoring(user_turns, scenario_id)


async def score_session(transcript: list[dict], scenario_id: str) -> dict:
    """Public async API for session scoring."""
    return await _score_session(transcript, scenario_id)
