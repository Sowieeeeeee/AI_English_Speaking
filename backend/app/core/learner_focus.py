"""Sanitize learner focus before it can reach a dialogue system prompt."""

from backend.app.core.knowledge_points import knowledge_point_label, normalize_knowledge_point

MAX_FOCUS_ITEMS = 3
MAX_SPAN_CHARS = 120


def _clean_span(value: object) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:MAX_SPAN_CHARS]


def normalize_learner_focus(items: object) -> list[dict]:
    if not isinstance(items, list):
        return []
    focus: list[dict] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        point = normalize_knowledge_point(item.get("knowledge_point"))
        wrong = _clean_span(item.get("wrong_span"))
        suggested = _clean_span(item.get("suggested_span"))
        if not wrong or not suggested or wrong == suggested or point in seen:
            continue
        seen.add(point)
        focus.append(
            {
                "knowledge_point": point,
                "knowledge_point_label": knowledge_point_label(point),
                "wrong_span": wrong,
                "suggested_span": suggested,
            }
        )
        if len(focus) == MAX_FOCUS_ITEMS:
            break
    return focus
