import asyncio

from backend.app.services import llm


def test_mock_llm_interview_follow_up():
    history = [
        {"role": "assistant", "text": "Tell me about yourself."},
        {"role": "user", "text": "I am a software engineer."},
    ]
    reply, used_mock = asyncio.run(llm.reply_in_scenario("interview", history))
    assert used_mock is True
    assert len(reply) > 10


def test_mock_llm_ordering_rotates():
    history = [{"role": "user", "text": "A latte please."}]
    reply1, _ = asyncio.run(llm.reply_in_scenario("ordering", history))
    history.append({"role": "assistant", "text": reply1})
    history.append({"role": "user", "text": "Hot please."})
    reply2, _ = asyncio.run(llm.reply_in_scenario("ordering", history))
    assert reply1 != reply2
