from dataclasses import dataclass


@dataclass(frozen=True)
class ScenarioConfig:
    id: str
    name: str
    description: str
    role_label: str
    theme: str
    opening_reply: str
    practice_hint: str


SCENARIO_CATALOG: dict[str, ScenarioConfig] = {
    "interview": ScenarioConfig(
        id="interview",
        name="Job Interview",
        description="Practice answering common interview questions in English.",
        role_label="Hiring Manager",
        theme="interview",
        opening_reply=(
            "Hi, thanks for coming in today. I'm Alex from HR. "
            "Could you briefly introduce yourself and tell me why you're interested in this role?"
        ),
        practice_hint="Respond as a job candidate. Use examples from your experience.",
    ),
    "ordering": ScenarioConfig(
        id="ordering",
        name="Ordering Food",
        description="Order at a cafe or restaurant naturally and politely.",
        role_label="Waiter",
        theme="ordering",
        opening_reply=(
            "Good afternoon! Welcome to Sunny Cafe. "
            "What can I get started for you today — something to drink or to eat?"
        ),
        practice_hint="Order politely. Ask about sizes, options, or the bill if you like.",
    ),
    "meeting": ScenarioConfig(
        id="meeting",
        name="Team Meeting",
        description="Share updates, ask questions, and respond in a work meeting.",
        role_label="Team Lead",
        theme="meeting",
        opening_reply=(
            "Morning everyone. Let's keep this short. "
            "Could you give a quick update on what you finished this week and what's blocking you?"
        ),
        practice_hint="Share progress clearly. Mention blockers and next steps.",
    ),
    "custom": ScenarioConfig(
        id="custom",
        name="Custom Scenario",
        description="Describe any situation you want to practice in English.",
        role_label="Conversation Partner",
        theme="custom",
        opening_reply="Hello! How can I help you today?",
        practice_hint="Speak naturally in English for your described situation.",
    ),
}


def get_scenario(scenario_id: str) -> ScenarioConfig | None:
    return SCENARIO_CATALOG.get(scenario_id)


def list_scenarios() -> list[ScenarioConfig]:
    return list(SCENARIO_CATALOG.values())
