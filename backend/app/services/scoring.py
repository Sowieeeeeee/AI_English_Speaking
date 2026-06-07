import json
import logging
import random
import re
from pathlib import Path

import httpx

from backend.app.config import PROJECT_ROOT, get_settings
from backend.app.services.llm import QWEN_CHAT_BASE

logger = logging.getLogger(__name__)

PROMPTS_DIR = PROJECT_ROOT / "backend" / "app" / "prompts"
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


def _mock_scoring(user_turns: list[dict]) -> dict:
    """Generate plausible mock scores without calling LLM."""
    scored_turns: list[dict] = []
    for ut in user_turns:
        grammar = random.randint(6, 9)
        fluency = random.randint(5, 9)
        relevance = random.randint(6, 10)
        vocabulary = random.randint(5, 9)
        overall = round((grammar + fluency + relevance + vocabulary) / 4)
        scored_turns.append(
            {
                "turn_index": ut["turn_index"],
                "grammar": grammar,
                "fluency": fluency,
                "relevance": relevance,
                "vocabulary": vocabulary,
                "overall": overall,
                "feedback": random.choice(MOCK_FEEDBACKS),
            }
        )
    return {
        "scored_at": "",
        "mock": True,
        "turns": scored_turns,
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
        "max_tokens": 150 * max(len(user_turns), 1),
    }

    try:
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
                preview = response.text[:300]
                logger.warning("LLM scoring error %s: %s", response.status_code, preview)
                return _mock_scoring(user_turns)

            body = response.json()
            content = body["choices"][0]["message"]["content"]
            scores = _parse_scoring_json(content, user_turns)

    except Exception as exc:
        logger.warning("LLM scoring failed, using mock: %s", exc)
        return _mock_scoring(user_turns)

    # Fill in turn_index from user_turns to ensure alignment
    for i, score in enumerate(scores):
        if i < len(user_turns):
            score["turn_index"] = user_turns[i]["turn_index"]

    return {
        "scored_at": datetime.now(timezone.utc).isoformat(),
        "mock": False,
        "turns": scores,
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
    """Score all user turns in a session transcript.

    Args:
        transcript: List of turn dicts with role, text, at.
        scenario_id: The scenario identifier.

    Returns:
        Scoring dict: {scored_at, mock, turns: [{turn_index, grammar, fluency, relevance, vocabulary, overall, feedback}]}
    """
    from datetime import datetime, timezone

    user_turns = _user_turns_from_transcript(transcript)
    if not user_turns:
        return {"scored_at": datetime.now(timezone.utc).isoformat(), "mock": True, "turns": []}

    api_key = _effective_llm_key()
    if not api_key:
        result = _mock_scoring(user_turns)
        result["scored_at"] = datetime.now(timezone.utc).isoformat()
        return result

    return await _llm_scoring(user_turns, scenario_id)


async def score_session(transcript: list[dict], scenario_id: str) -> dict:
    """Public async API for session scoring."""
    return await _score_session(transcript, scenario_id)
