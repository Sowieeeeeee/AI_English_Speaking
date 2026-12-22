from backend.app.core.knowledge_points import (
    KNOWLEDGE_POINTS,
    knowledge_point_label,
    normalize_knowledge_point,
)


def test_known_ids_are_stable():
    assert set(KNOWLEDGE_POINTS) == {
        "tense.simple_past",
        "tense.present_perfect",
        "tense.agreement",
        "article",
        "preposition",
        "word_order",
        "collocation",
        "vocabulary",
        "other",
    }


def test_unknown_and_malformed_values_fall_back_to_other():
    for value in ("pronunciation", "", None, 3, ["article"]):
        assert normalize_knowledge_point(value) == "other"


def test_known_id_is_normalized_and_labelled():
    assert normalize_knowledge_point(" Tense.Simple_Past ") == "tense.simple_past"
    assert knowledge_point_label("tense.simple_past") == "一般过去时"
    assert knowledge_point_label("nope") == "其他"
