"""Fixed learner knowledge points used by review and long-term memory."""

FALLBACK_POINT = "other"

KNOWLEDGE_POINTS: dict[str, str] = {
    "tense.simple_past": "一般过去时",
    "tense.present_perfect": "现在完成时",
    "tense.agreement": "主谓一致",
    "article": "冠词",
    "preposition": "介词",
    "word_order": "语序",
    "collocation": "搭配",
    "vocabulary": "用词",
    FALLBACK_POINT: "其他",
}


def normalize_knowledge_point(value: object) -> str:
    if isinstance(value, str):
        candidate = value.strip().lower()
        if candidate in KNOWLEDGE_POINTS:
            return candidate
    return FALLBACK_POINT


def knowledge_point_label(point: str) -> str:
    return KNOWLEDGE_POINTS.get(point, KNOWLEDGE_POINTS[FALLBACK_POINT])
