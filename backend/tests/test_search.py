from conftest import BOB
from fastapi.testclient import TestClient
from test_identity import chat


def search(client: TestClient, query: str, **kwargs) -> list[dict]:
    res = client.post("/api/conversations/search", json={"query": query}, **kwargs)
    assert res.status_code == 200
    return res.json()


def test_finds_titles_first_then_messages(client: TestClient, fake_model: None) -> None:
    padding = "nothing to see here " * 10
    chat(client, "Grinder settings")
    chat(client, f"{padding}\n and the GRINDER is loud {padding}")
    chat(client, "something else")

    title, message = search(client, "grind")
    assert title["title"] == "Grinder settings"
    assert message["position"] == 0
    assert "and the GRINDER is loud" in message["snippet"]
    assert message["snippet"].startswith("…") and message["snippet"].endswith("…")
    assert len(message["snippet"]) <= 162


def test_every_word_has_to_match_and_wildcards_are_plain_text(
    client: TestClient, fake_model: None
) -> None:
    chat(client, "the espresso machine is 100% broken")
    assert len(search(client, "machine espresso")) == 1
    assert search(client, "machine latte") == []
    assert len(search(client, "100%")) == 1
    assert search(client, "e%o") == []
    assert search(client, "  ") == []


def test_shows_the_newest_matching_message(
    client: TestClient, fake_model: None
) -> None:
    id = chat(client, "beans one")[0][1]["conversation_id"]
    client.post("/api/chat", json={"message": "beans two", "conversation_id": id})
    [match] = search(client, "beans")
    assert (match["id"], match["position"], match["snippet"]) == (id, 2, "beans two")


def test_never_finds_someone_elses_chats(client: TestClient, fake_model: None) -> None:
    chat(client, "alice's secret")
    assert search(client, "secret", headers=BOB) == []
