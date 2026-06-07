from backend.app.core.context_excerpt import dialogue_excerpt, truncate_text
from backend.app.core.upload_limits import DIALOGUE_EXCERPT_CHARS
from backend.app.services import llm


def test_teaching_style_only_in_custom_messages():
    history = [{"role": "user", "text": "Tell me about SINR."}]
    custom_msgs = llm._build_messages("custom", history)
    interview_msgs = llm._build_messages("interview", history)
    custom_system = custom_msgs[0]["content"]
    interview_system = interview_msgs[0]["content"]
    assert "Teaching voice" in custom_system
    assert "discussion facilitator" in custom_system.lower()
    assert "Teaching voice" not in interview_system


def test_explanation_mode_block_when_user_asks_why():
    history = [{"role": "user", "text": "Why is this convex?"}]
    msgs = llm._build_messages("custom", history, explanation_mode=True)
    assert "EXPLANATION_MODE" in msgs[0]["content"]


def test_user_requests_explanation_detects_keywords():
    assert llm.user_requests_explanation([{"role": "user", "text": "Why is SINR important?"}])
    assert llm.user_requests_explanation([{"role": "user", "text": "What does modulation mean?"}])
    assert llm.user_requests_explanation([{"role": "user", "text": "这个什么意思"}])
    assert not llm.user_requests_explanation([{"role": "user", "text": "I think power affects range."}])


def test_dialogue_excerpt_uses_summary_then_truncates():
    long_text = "A" * 5000
    material = {"excerpt": long_text, "excerpt_summary": "B" * 100, "filename": "doc.txt"}
    assert dialogue_excerpt(material) == "B" * 100

    material_no_summary = {"excerpt": long_text, "filename": "doc.txt"}
    slim = dialogue_excerpt(material_no_summary)
    assert len(slim) <= DIALOGUE_EXCERPT_CHARS
    assert slim.endswith("...")


def test_truncate_text_no_ellipsis_when_short():
    assert truncate_text("hello", 100) == "hello"
