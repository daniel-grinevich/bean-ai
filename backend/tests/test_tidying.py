"""The nightly tidying of facts, its history and its undo. test_tidy_job.py has the Temporal side."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import timedelta
from uuid import UUID, uuid4

import psycopg
import pytest
from conftest import ALICE, BOB, compares
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, UserPromptPart
from pydantic_ai.models import Model
from pydantic_ai.models.function import AgentInfo, FunctionModel
from sqlalchemy.ext.asyncio import AsyncSession
from vllm_fake import FakeSwitcher, vllm_running

from bean_ai_backend.agents.tidier import (
    Merge,
    both_true,
    replaces,
    second_look,
    suggest_merges,
    tidier,
)
from bean_ai_backend.core.clock import today
from bean_ai_backend.core.config import settings
from bean_ai_backend.core.database import make_sessions, open_engine
from bean_ai_backend.lib.vllm import VllmClient
from bean_ai_backend.services.memory import memories, tidying
from bean_ai_backend.services.memory.constants import MAX_TOTAL_CHARS


@asynccontextmanager
async def open_session(url: str) -> AsyncIterator[AsyncSession]:
    async with open_engine(url) as engine, make_sessions(engine).begin() as session:
        yield session


LOCAL = "qwen3-coder-30b"
Suggestion = tuple[list[int], str, str]


class Facts:
    """One test's database, and the people in it."""

    def __init__(self, client: TestClient, url: str) -> None:
        self.client = client
        self.url = url
        self.alice = self._user(ALICE)
        self.bob = self._user(BOB)
        # Old facts that the second look says aren't about the same thing.
        self.unrelated: set[str] = set()

    def _user(self, who: dict[str, str]) -> UUID:
        assert self.client.get("/api/me", headers=who).status_code == 200
        sub = who["X-Forwarded-User"]
        [(id,)] = self.sql("select id from users where zitadel_sub = %s", sub)
        return id

    def sql(self, statement: str, *args: object) -> list[tuple]:
        with psycopg.connect(self.url, autocommit=True) as c:
            done = c.execute(statement.encode(), args)
            return done.fetchall() if done.description else []

    def add(self, user: UUID, *facts: str) -> list[UUID]:
        # Apart in time, so that their order is certain.
        return [
            self.sql(
                "insert into personal_memories (user_id, content, created_at)"
                " values (%s, %s, clock_timestamp()) returning id",
                user,
                fact,
            )[0][0]
            for fact in facts
        ]

    def page(self, who: dict[str, str] = ALICE) -> dict[str, list[dict]]:
        return self.client.get("/api/memories", headers=who).json()

    def used(self, who: dict[str, str] = ALICE) -> list[str]:
        return [m["content"] for m in self.page(who)["user"]]

    def id_of(self, content: str, who: dict[str, str] = ALICE) -> str:
        notes = [n for kind in self.page(who).values() for n in kind]
        [id] = [n["id"] for n in notes if n["content"] == content]
        return id

    def call(self, action: str, id: str, who: dict[str, str] = ALICE) -> int:
        url = f"/api/memories/{id}"
        if action == "delete":
            return self.client.delete(url, headers=who).status_code
        return self.client.post(f"{url}/{action}", headers=who).status_code

    def everything(self) -> list[list[tuple]]:
        tables = ("personal_memories", "memory_replacements", "memory_tidy_marks")
        return [self.sql(f"select * from {t} order by 1") for t in tables]

    def due(self) -> list[UUID]:
        async def run() -> list[UUID]:
            async with open_session(self.url) as session:
                return await tidying.people_to_tidy(session)

        return asyncio.run(run())

    def tidy(
        self, user: UUID, model: Model, vllm: VllmClient | None = None
    ) -> tidying.Outcome:
        async def run() -> tidying.Outcome:
            async with open_engine(self.url) as engine:
                return await tidying.tidy(
                    make_sessions(engine), vllm or vllm_running(LOCAL), user
                )

        with (
            tidier.override(model=model),
            second_look.override(model=compares(self.unrelated)),
            both_true.override(model=compares(set())),
        ):
            return asyncio.run(run())


@pytest.fixture
def facts(
    client: TestClient, database_url: str, monkeypatch: pytest.MonkeyPatch
) -> Facts:
    monkeypatch.setattr(settings, "vllm_url", "http://vllm.test")
    return Facts(client, database_url)


def suggests(
    *merges: Suggestion, meanwhile: Callable[[], object] = lambda: None
) -> FunctionModel:
    """A model that suggests these merges, after something happened."""

    async def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        await asyncio.to_thread(meanwhile)
        found = [{"numbers": n, "reason": r, "fact": f} for n, r, f in merges]
        return ModelResponse(parts=[TextPart(json.dumps({"merges": found}))])

    return FunctionModel(answer)


def never(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
    raise AssertionError("no model may be asked")


DIET = ("The user is vegetarian.", "The user is vegan.")
VEGAN: Suggestion = ([1, 2], "outdated", "The user is vegan.")


def merged(facts: Facts) -> str:
    """Alice's diet, tidied; returns the id of the fact that is left."""
    facts.add(facts.alice, *DIET)
    assert facts.tidy(facts.alice, suggests(VEGAN)) == "merged"
    return facts.id_of("The user is vegan.")


def test_a_merge_keeps_the_earlier_wordings(facts: Facts) -> None:
    facts.add(facts.alice, *DIET, "The user has a cat.")
    assert facts.due() == [facts.alice]
    assert facts.tidy(facts.alice, suggests(VEGAN)) == "merged"
    assert sorted(facts.used()) == ["The user has a cat.", "The user is vegan."]
    [note] = [n for n in facts.page()["user"] if "vegan" in n["content"]]
    assert sorted(e["content"] for e in note["earlier"]) == sorted(DIET)
    assert {e["reason"] for e in note["earlier"]} == {"outdated"}
    assert all(e["replaced_at"] for e in note["earlier"])
    # Nothing is new any more, until there is a new fact.
    assert facts.due() == []
    facts.add(facts.alice, "The user likes tea.")
    assert facts.due() == [facts.alice]


def test_a_merge_that_loses_a_fact_is_left_out(
    facts: Facts, caplog: pytest.LogCaptureFixture
) -> None:
    dog = "The user's dog is a beagle."
    facts.add(facts.alice, *DIET, "The user lives in Lisbon.", dog)
    facts.unrelated = {dog}
    lisbon: Suggestion = ([3, 4], "same", "The user lives in Lisbon.")
    assert facts.tidy(facts.alice, suggests(VEGAN, lisbon)) == "merged"
    assert set(facts.used()) == {
        dog,
        "The user is vegan.",
        "The user lives in Lisbon.",
    }
    assert "left out 1 of 2 merges" in caplog.text
    assert "beagle" not in caplog.text
    # It isn't suggested again every night.
    assert facts.due() == []


@pytest.mark.parametrize(
    ("old", "new", "relation", "both", "expected"),
    [
        ("Has a beagle called Rex.", "Has a beagle.", "says_it_too", None, False),
        ("Has a beagle.", "Has a beagle called Rex.", "says_it_too", None, True),
        ("Has a dog called Rex.", "Has a dog called Bo.", "says_it_too", None, False),
        ("Has 2 dogs.", "Has some dogs.", "says_it_too", None, False),
        ("Likes tea and jazz.", "Likes tea.", "makes_it_wrong", "no", True),
        ("Has a cat, Miso.", "Has a cat, Kiwi.", "makes_it_wrong", "yes", False),
        ("Likes tea.", "Is a pirate.", "something_else", None, False),
    ],
)
def test_the_second_look(
    old: str, new: str, relation: str, both: str | None, expected: bool
) -> None:
    """`both` is the answer to the third question; None if it must not be asked."""

    def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        second = str(messages[0].parts[-1].content).startswith("Old: ")
        assert second or both
        said = {"relation": relation} if second else {"answer": both}
        return ModelResponse(parts=[TextPart(json.dumps(said))])

    assert asyncio.run(replaces(FunctionModel(answer), old, new)) is expected


def test_other_people_are_never_touched(facts: Facts) -> None:
    facts.add(facts.alice, *DIET)
    bobs = facts.add(facts.bob, "Bob is vegetarian.", "Bob is vegan.")
    asked: list[str] = []

    def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        asked.append(str(messages))
        # Bob's two would be 3 and 4, if they were in the list.
        answer = {"numbers": [1, 3], "reason": "same", "fact": "Bob is vegan."}
        return ModelResponse(parts=[TextPart(json.dumps({"merges": [answer]}))])

    before = facts.everything()
    assert facts.tidy(facts.alice, FunctionModel(model)) == "bad_answer"
    assert facts.everything() == before
    assert "vegetarian" in asked[0] and "Bob" not in asked[0]

    # Even if Bob's ids got this far.
    async def force() -> None:
        async with open_session(facts.url) as session:
            seen = await tidying.take_snapshot(session, facts.bob)
            merge = tidying.CheckedMerge(bobs, "Gone.", "same")
            await tidying.apply(session, facts.alice, seen, [merge])

    with pytest.raises(tidying.ChangedMeanwhile):
        asyncio.run(force())
    assert facts.everything() == before

    facts.tidy(facts.alice, suggests(VEGAN))
    id = facts.id_of("The user is vegan.")
    for action in ("undo", "decline", "delete"):
        assert facts.call(action, id, BOB) == 404
    assert facts.used() == ["The user is vegan."]
    assert facts.used(BOB) == ["Bob is vegetarian.", "Bob is vegan."]
    assert all(n["earlier"] == [] for n in facts.page(BOB)["user"])


@pytest.mark.parametrize(
    "bad",
    [
        [([1], "same", "The user is vegan.")],
        [([1, 1], "same", "The user is vegan.")],
        [([0, 1], "same", "The user is vegan.")],
        [([1, 99], "same", "The user is vegan.")],
        # One good and one bad: neither happens.
        [VEGAN, ([2, 3], "same", "The user has a cat.")],
        [([1, 2], "same", "  ")],
        [([1, 2], "same", "The user's password is tofu.")],
        [([1, 2], "same", "The user is vegan." + "x" * 300)],
        # Longer than both together, so something was added.
        [([1, 2], "same", "The user is vegan and " + "y" * 30)],
        # Already another fact.
        [([1, 2], "same", "The user has a cat.")],
        # The user took this one back.
        [([1, 2], "same", "The user likes tofu.")],
    ],
)
def test_a_bad_answer_changes_nothing(
    facts: Facts, bad: list[Suggestion], caplog: pytest.LogCaptureFixture
) -> None:
    facts.add(facts.alice, *DIET, "The user has a cat.", "The user likes tofu.")
    facts.call("decline", facts.id_of("The user likes tofu."))
    before = facts.everything()
    assert facts.tidy(facts.alice, suggests(*bad)) == "bad_answer"
    assert facts.everything() == before
    # It says so, without the facts, and the next night tries again.
    assert "changed nothing" in caplog.text
    assert "The user" not in caplog.text
    assert facts.due() == [facts.alice]


def test_an_answer_in_the_wrong_format_changes_nothing(
    facts: Facts, caplog: pytest.LogCaptureFixture
) -> None:
    def chatty(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        return ModelResponse(parts=[TextPart("Sure! The user is vegan now.")])

    facts.add(facts.alice, *DIET)
    before = facts.everything()
    assert facts.tidy(facts.alice, FunctionModel(chatty)) == "no_answer"
    assert facts.everything() == before
    assert "vegan" not in caplog.text


@pytest.mark.parametrize(
    "change",
    [
        lambda f: f.sql(
            "update personal_memories set content = 'The user is a vegan chef.'"
            " where content = 'The user is vegan.'"
        ),
        lambda f: f.call("decline", f.id_of("The user is vegan.")),
        lambda f: f.call("delete", f.id_of("The user is vegetarian.")),
        # Not in the merge, but the model saw it.
        lambda f: f.call("decline", f.id_of("The user has a cat.")),
        lambda f: f.sql(
            "insert into memory_ends select id, current_date + 9 from personal_memories"
            " where content = 'The user is vegan.'"
        ),
    ],
    ids=["edited", "declined", "deleted", "another declined", "ends now"],
)
def test_a_fact_that_changed_while_the_job_ran_wins(
    facts: Facts, change: Callable[[Facts], object]
) -> None:
    facts.add(facts.alice, *DIET, "The user has a cat.")
    after_change: list[list[list[tuple]]] = []

    def meanwhile() -> None:
        change(facts)
        after_change.append(facts.everything())

    model = suggests(VEGAN, meanwhile=meanwhile)
    assert facts.tidy(facts.alice, model) == "changed_meanwhile"
    assert [facts.everything()] == after_change


def test_a_fact_added_while_the_job_ran_waits_for_the_next_night(facts: Facts) -> None:
    facts.add(facts.alice, *DIET)
    model = suggests(VEGAN, meanwhile=lambda: facts.add(facts.alice, "Has a cat."))
    assert facts.tidy(facts.alice, model) == "merged"
    assert sorted(facts.used()) == ["Has a cat.", "The user is vegan."]
    assert facts.due() == [facts.alice]


# Which model


@pytest.mark.parametrize("state", ["not set", "down", "loading", "not ours"])
def test_without_a_local_model_nothing_happens(
    facts: Facts,
    state: str,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # A cloud model is ready to use, and is still not used.
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")
    monkeypatch.setattr(settings, "open_router_key", "test-key")
    switcher = FakeSwitcher(LOCAL)
    switcher.running, switcher.loading = None, LOCAL
    vllm = {
        "down": vllm_running(None),
        "loading": switcher.client(),
        "not ours": vllm_running("claude-sonnet-5"),
    }
    facts.add(facts.alice, *DIET)
    before = facts.everything()

    async def run() -> tidying.Outcome:
        async with open_engine(facts.url) as engine:
            return await tidying.tidy(
                make_sessions(engine), vllm.get(state), facts.alice
            )

    with tidier.override(model=FunctionModel(never)):
        assert asyncio.run(run()) == "no_local_model"
    assert facts.everything() == before
    assert "Tidying is skipped" in caplog.text
    assert switcher.loading == LOCAL
    assert facts.due() == [facts.alice]


def test_the_gpu_lock_is_not_taken(facts: Facts) -> None:
    before = facts.sql("select * from gpu_lock")
    merged(facts)
    assert facts.sql("select * from gpu_lock") == before


def test_a_model_that_stops_answering_changes_nothing(facts: Facts) -> None:
    async def slow(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        raise TimeoutError

    facts.add(facts.alice, *DIET)
    assert facts.tidy(facts.alice, FunctionModel(slow)) == "no_answer"
    assert sorted(facts.used()) == sorted(DIET)


def test_one_fact_needs_no_model(facts: Facts) -> None:
    facts.add(facts.alice, "The user has a cat.")
    assert facts.tidy(facts.alice, FunctionModel(never)) == "nothing_to_merge"
    assert facts.due() == []


# Undo and delete


def test_undo_brings_the_facts_back_for_good(facts: Facts) -> None:
    id = merged(facts)
    assert facts.call("undo", id) == 204
    assert facts.used() == list(DIET)
    assert all(n["earlier"] == [] for n in facts.page()["user"])
    assert facts.call("undo", id) == 404
    # The next nights leave them alone, also when there is something new to compare.
    assert facts.due() == []
    facts.add(facts.alice, "The user has a cat.")
    assert facts.tidy(facts.alice, FunctionModel(never)) == "nothing_to_merge"


def test_undo_goes_back_one_merge_at_a_time(facts: Facts) -> None:
    merged(facts)
    facts.add(facts.alice, "The user eats no animal products.")
    short = ([1, 2], "same", "The user is strictly vegan.")
    assert facts.tidy(facts.alice, suggests(short)) == "merged"
    [note] = facts.page()["user"]
    assert len(note["earlier"]) == 4
    assert facts.call("undo", note["id"]) == 204
    assert sorted(facts.used()) == [
        "The user eats no animal products.",
        "The user is vegan.",
    ]
    assert facts.call("undo", facts.id_of("The user is vegan.")) == 204
    assert sorted(facts.used()) == [
        "The user eats no animal products.",
        "The user is vegan.",
        "The user is vegetarian.",
    ]


def test_undo_with_a_fact_that_was_said_again(facts: Facts) -> None:
    id = merged(facts)
    facts.add(facts.alice, "The user is vegetarian.")
    assert facts.call("undo", id) == 204
    assert sorted(facts.used()) == sorted(DIET)
    assert facts.sql("select count(*) from personal_memories") == [(2,)]


def test_undo_that_does_not_fit_changes_nothing(facts: Facts) -> None:
    id = merged(facts)
    facts.add(facts.alice, *(f"{n}" + "x" * 198 for n in range(10, 19)))
    left = MAX_TOTAL_CHARS - sum(len(f) for f in facts.used())
    facts.add(facts.alice, "y" * left)
    before = facts.everything()
    assert facts.call("undo", id) == 409
    assert facts.everything() == before


def test_forgetting_a_merged_fact_does_not_bring_the_old_ones_back(
    facts: Facts,
) -> None:
    id = merged(facts)
    assert facts.call("decline", id) == 204
    assert facts.used() == []
    assert facts.call("undo", id) == 404
    [note] = facts.page()["declined"]
    assert len(note["earlier"]) == 2

    async def known() -> set[str]:
        async with open_session(facts.url) as session:
            every = await memories.every_fact(session, facts.alice)
            return {k.content for k in every if k.declined}

    # So the learner won't note the old wording either.
    assert asyncio.run(known()) == set(DIET)


def test_delete_takes_the_whole_history_with_it(facts: Facts) -> None:
    merged(facts)
    facts.add(facts.alice, "The user eats no meat.")
    again = ([1, 2], "same", "The user is vegan, no meat.")
    assert facts.tidy(facts.alice, suggests(again)) == "merged"
    facts.add(facts.alice, "The user has a cat.")
    assert facts.call("delete", facts.id_of("The user is vegan, no meat.")) == 204
    assert facts.used() == ["The user has a cat."]
    assert facts.sql("select content from personal_memories") == [
        ("The user has a cat.",)
    ]
    assert facts.sql("select * from memory_replacements") == []


def test_an_earlier_wording_cannot_be_used_by_its_id(facts: Facts) -> None:
    [old, _] = facts.add(facts.alice, *DIET)
    facts.tidy(facts.alice, suggests(VEGAN))
    for action in ("undo", "decline", "delete"):
        assert facts.call(action, str(old)) == 404
        assert facts.call(action, str(uuid4())) == 404
    assert facts.used() == ["The user is vegan."]


def test_facts_with_an_end_are_left_out(facts: Facts) -> None:
    facts.add(facts.alice, "The user lives in Lisbon.")
    [trip] = facts.add(facts.alice, "The user is in Porto.")
    facts.sql(
        "insert into memory_ends values (%s, %s)", trip, today() + timedelta(days=3)
    )
    assert facts.tidy(facts.alice, FunctionModel(never)) == "nothing_to_merge"
    assert facts.due() == []


def test_the_model_gets_the_facts_in_order(facts: Facts) -> None:
    async def run(model: Model) -> list[Merge]:
        return await suggest_merges(model, [(today(), "A."), (today(), "B.")])

    seen: list[str] = []

    def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        last = messages[-1].parts[-1]
        assert isinstance(last, UserPromptPart)
        seen.append(str(last.content))
        return ModelResponse(parts=[TextPart('{"merges": []}')])

    assert asyncio.run(run(FunctionModel(model))) == []
    assert seen == [f"1. ({today()}) A.\n2. ({today()}) B."]


def test_nothing_personal_is_logged(
    facts: Facts, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG, logger="bean_ai_backend")
    facts.call("undo", merged(facts))
    assert "veg" not in caplog.text
