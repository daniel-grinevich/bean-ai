"""Facts that are only true until a day the user named."""

import json
from datetime import date, timedelta
from zoneinfo import ZoneInfo

import psycopg
import pytest
from conftest import BOB
from fastapi.testclient import TestClient
from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    TextPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel
from test_api import events

from bean_ai_backend.agents.ends import how_long, last_day
from bean_ai_backend.agents.factory import get_agent
from bean_ai_backend.agents.learner import End, Fact, Facts, learner
from bean_ai_backend.core.clock import today
from bean_ai_backend.core.config import Settings, agents, model_registry, settings

SOON = today() + timedelta(days=3)
UNTIL = f"until {SOON:%A}"
LATER = SOON + timedelta(days=2)
UNTIL_LATER = f"until {LATER:%A}"
LISBON = "The user is in Lisbon."


class Chat:
    def __init__(self, client: TestClient) -> None:
        self.client = client
        self.agent = get_agent(agents.default, model_registry.default)
        self.prompt = ""

    def say(
        self, message: str, tool: dict[str, object] | None = None, **kwargs
    ) -> tuple[dict, str]:
        """One message; returns the chat's events and what write_memory answered, if it's called."""
        answers: list[str] = []

        async def model(messages: list[ModelMessage], info: AgentInfo):
            self.prompt = info.instructions or ""
            for part in messages[-1].parts:
                if isinstance(part, ToolReturnPart):
                    answers.append(str(part.content))
            if tool and not answers:
                args = json.dumps({"about": "user", "facts": [LISBON], **tool})
                yield {0: DeltaToolCall(name="write_memory", json_args=args)}
            else:
                yield "ok"

        with self.agent.override(model=FunctionModel(stream_function=model)):
            res = self.client.post("/api/chat", json={"message": message}, **kwargs)
        result = events(res.text)
        assert result[-1] == ("done", {}), res.text
        return dict(result), "".join(answers)

    def page(self, kind: str, **kwargs) -> list[tuple[str, str | None]]:
        notes = self.client.get("/api/memories", **kwargs).json()[kind]
        return [(n["content"], n["ends_on"]) for n in notes]


@pytest.fixture
def chat(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> Chat:
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")
    return Chat(client)


def finds(quote: str, last_day: date, asked: list[str] | None = None) -> FunctionModel:
    """A learner that finds Lisbon, ending on that day because of that quote."""

    async def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if asked is not None:
            last = messages[-1].parts[-1]
            assert isinstance(last, UserPromptPart)
            asked.append(str(last.content))
        ends = End(quote=quote, last_day=last_day)
        found = Facts(facts=[Fact(quote="I'm in Lisbon", fact=LISBON, ends=ends)])
        return ModelResponse(parts=[TextPart(found.model_dump_json())])

    return FunctionModel(answer)


def later(monkeypatch: pytest.MonkeyPatch, day: date) -> None:
    for module in ("services.memory.memories", "services.memory.learning"):
        monkeypatch.setattr(f"bean_ai_backend.{module}.today", lambda: day)


def test_the_learner_saves_an_end_the_user_said(
    chat: Chat, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []
    with learner.override(model=finds(UNTIL, SOON, asked)):
        said, _ = chat.say(f"I'm in Lisbon {UNTIL}")
    assert f"Today is {today():%A} {today()}" in asked[0]
    [note] = said["memory"]["saved"]
    assert (note["content"], note["ends_on"]) == (LISBON, str(SOON))
    chat.say("hi")
    assert f"{LISBON} (until {SOON:%A} {SOON})" in chat.prompt

    # Its last day still counts, the day after doesn't.
    later(monkeypatch, SOON)
    chat.say("hi")
    assert LISBON in chat.prompt
    assert chat.page("expired") == []
    later(monkeypatch, SOON + timedelta(days=1))
    chat.say("hi")
    assert LISBON not in chat.prompt
    assert chat.page("user") == []
    assert chat.page("expired") == [(LISBON, str(SOON))]
    assert chat.page("expired", headers=BOB) == []


def test_an_end_the_user_did_not_say_is_dropped(chat: Chat) -> None:
    with learner.override(model=finds(UNTIL, SOON)):
        said, _ = chat.say("I'm in Lisbon, where can I eat?")
    assert [n["ends_on"] for n in said["memory"]["saved"]] == [None]


def test_a_new_end_replaces_the_old_one(chat: Chat) -> None:
    with learner.override(model=finds(UNTIL, SOON)):
        chat.say(f"I'm in Lisbon {UNTIL}")
        again, _ = chat.say(f"As I said, I'm in Lisbon {UNTIL}")
    assert "memory" not in again
    with learner.override(model=finds(UNTIL_LATER, LATER)):
        said, _ = chat.say(f"I'm in Lisbon {UNTIL_LATER} after all")
    assert [n["ends_on"] for n in said["memory"]["saved"]] == [str(LATER)]
    assert chat.page("user") == [(LISBON, str(LATER))]


def test_a_declined_fact_is_not_learned_again_with_another_end(chat: Chat) -> None:
    with learner.override(model=finds(UNTIL, SOON)):
        said, _ = chat.say(f"I'm in Lisbon {UNTIL}")
    id = said["memory"]["saved"][0]["id"]
    chat.client.post(f"/api/memories/{id}/decline")
    with learner.override(model=finds(UNTIL_LATER, LATER)):
        again, _ = chat.say(f"I'm in Lisbon {UNTIL_LATER}")
    assert "memory" not in again
    assert chat.page("user") == []


def test_an_expired_fact_can_become_true_again(
    chat: Chat, monkeypatch: pytest.MonkeyPatch
) -> None:
    with learner.override(model=finds(UNTIL, SOON)):
        chat.say(f"I'm in Lisbon {UNTIL}")
    later(monkeypatch, SOON + timedelta(days=30))
    assert chat.page("user") == []
    with learner.override(model=finds("not said", SOON)):
        chat.say("I'm in Lisbon, I moved here!")
    assert chat.page("user") == [(LISBON, None)]
    assert chat.page("expired") == []


def test_write_memory_takes_an_end(chat: Chat) -> None:
    _, answer = chat.say(UNTIL, {"until": str(SOON)})
    assert answer.startswith("Saved 1 of 1.")
    assert chat.page("user") == [(LISBON, str(SOON))]


@pytest.mark.parametrize(
    ("tool", "why"),
    [
        ({"until": "Friday"}, "has to be a date"),
        ({"until": str(today() - timedelta(days=1))}, "already passed"),
        ({"until": str(SOON), "about": "work"}, "only facts about the user"),
    ],
)
def test_an_end_that_makes_no_sense_is_explained(
    chat: Chat, tool: dict[str, object], why: str
) -> None:
    _, answer = chat.say("hi", tool)
    assert why in answer
    assert chat.page("user") == chat.page("work") == []


def test_expired_facts_leave_room_for_others(chat: Chat, database_url: str) -> None:
    chat.say("hi")
    with psycopg.connect(database_url) as c:
        c.execute(
            "with old as (insert into personal_memories (user_id, content)"
            " select u.id, n || repeat('x', 199) from users u, generate_series(1, 9) n"
            " returning id) insert into memory_ends select id, '2020-01-01' from old"
        )
    assert chat.say("hi", {"facts": ["y" * 300]})[1].startswith("Saved 1 of 1.")


def test_today_is_the_users_day(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TIMEZONE", "Europe/Lisbon")
    assert Settings().timezone == ZoneInfo("Europe/Lisbon")
    days: list[date] = []
    for zone in ("Etc/GMT-14", "Etc/GMT+12"):
        monkeypatch.setattr(settings, "timezone", ZoneInfo(zone))
        days.append(today())
    # 26 hours apart, so never the same day.
    assert days[0] > days[1]


WEDNESDAY = date(2026, 9, 2)


@pytest.mark.parametrize(
    ("words", "expected"),
    [
        ("until tomorrow", date(2026, 9, 3)),
        ("until Thursday", date(2026, 9, 3)),
        ("until Wednesday", date(2026, 9, 9)),
        ("until next Thursday", date(2026, 9, 10)),
        ("till this Sunday", date(2026, 9, 6)),
        ("until the end of the week", date(2026, 9, 6)),
        ("until the end of next week", date(2026, 9, 13)),
        ("until the end of September", None),
        ("through the end of the month", date(2026, 9, 30)),
        ("until the end of next month", date(2026, 10, 31)),
        ("until the end of the year", date(2026, 12, 31)),
        ("until September 20th", date(2026, 9, 20)),
        ("until the 15th of October", date(2026, 10, 15)),
        ("until 5 Jan", date(2027, 1, 5)),
        ("until May 1, 2028", date(2028, 5, 1)),
        ("until June 31st", None),
        ("for the next 10 days", date(2026, 9, 12)),
        ("for another two weeks", date(2026, 9, 16)),
        ("for a month", date(2026, 10, 2)),
        ("for six months", date(2027, 3, 2)),
        ("bis Freitag", None),
    ],
)
def test_the_last_day_is_worked_out(words: str, expected: date | None) -> None:
    assert last_day(words, WEDNESDAY) == expected


def test_months_have_different_lengths() -> None:
    assert last_day("for a month", date(2026, 1, 31)) == date(2026, 2, 28)
    assert last_day("until the end of next month", date(2026, 12, 31)) == date(
        2027, 1, 31
    )
    assert last_day("until february 29", date(2027, 1, 2)) is None


@pytest.mark.parametrize(
    ("message", "quote", "expected"),
    [
        ("I'm in Berlin for a bit, any tips?", "I'm in Berlin", "unknown"),
        ("I'm temporarily in Cork", "I'm temporarily in Cork", "unknown"),
        ("I'm in Lima for a few days", "I'm in Lima", "unknown"),
        ("I'm in Ghent until Friday. Coffee?", "I'm in Ghent", date(2026, 9, 4)),
        ("I've been a nurse for a while", "I've been a nurse", None),
        ("I have lived here for two years", "I have lived here", None),
        # What comes after the comma is about something else.
        ("I'm a nurse, off until Friday", "I'm a nurse", None),
        ("I'm a nurse", "something else", None),
    ],
)
def test_how_long_reads_the_rest_of_the_clause(
    message: str, quote: str, expected: date | str | None
) -> None:
    assert how_long(message, quote, WEDNESDAY) == expected


def test_something_that_ends_at_an_unknown_time_is_not_saved(chat: Chat) -> None:
    with learner.override(model=finds("for a bit", SOON)):
        said, _ = chat.say("I'm in Lisbon for a bit, where can I eat?")
    assert "memory" not in said
    assert chat.page("user") == []


def test_our_day_wins_over_the_models(chat: Chat) -> None:
    with learner.override(model=finds("until tomorrow", SOON + timedelta(days=9))):
        said, _ = chat.say("I'm in Lisbon until tomorrow")
    [note] = said["memory"]["saved"]
    assert note["ends_on"] == str(today() + timedelta(days=1))
