"""`asst notify` and the live events (`A0-runtime` AC-25, spec 6.7)."""

from pathlib import Path

import pytest
from fakes import ScriptedModel
from test_chat_api import NOW, Service, running

from assistant.adapters.store import Store
from assistant.entrypoints.cli import main


@pytest.fixture
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "assistant.sqlite3"
    monkeypatch.setenv("ASSISTANT_DB", str(path))
    return path


def test_rt_ac25_notify_adds_to_the_newest_chat_and_reaches_the_open_event_stream(
    db: Path,
) -> None:
    async def scenario(service: Service) -> None:
        anna = await service.log_in("anna")
        older = await anna.new_chat("older")
        newer = await anna.new_chat("newer")
        events = await anna.stream("/api/events")
        boris = await service.log_in("boris")
        other = await boris.stream("/api/events")

        # `asst` shares nothing with the service but the database file.
        assert main(["notify", "anna", "EURUSD alert"]) == 0

        chat = await events.next_data()
        message = await events.next_data()
        assert chat["type"] == "chat"
        assert chat["chat"]["id"] == newer
        assert chat["chat"]["unread"] is True
        assert message["type"] == "message"
        assert message["chat_id"] == newer
        assert message["message"]["role"] == "notice"
        assert message["message"]["parts"] == [{"type": "text", "text": "EURUSD alert"}]
        listed = (await anna.get("/api/chats")).json()
        assert [(c["id"], c["unread"]) for c in listed] == [(newer, True), (older, False)]
        assert await other.silent()

        await anna.get(f"/api/chats/{newer}")
        read = await events.next_data()
        assert read["chat"]["unread"] is False

    running(db, ScriptedModel(*[[]] * 2), scenario)


def test_rt_ac25_notify_opens_a_chat_for_a_trader_without_one(db: Path) -> None:
    async def scenario(service: Service) -> None:
        anna = await service.log_in("anna")
        events = await anna.stream("/api/events")

        assert main(["notify", "anna", "Daily loss limit is close"]) == 0

        chat = (await events.next_data())["chat"]
        assert (chat["title"], chat["unread"]) == ("Daily loss limit is close", True)
        assert (await events.next_data())["chat_id"] == chat["id"]
        assert [c["id"] for c in (await anna.get("/api/chats")).json()] == [chat["id"]]

    running(db, ScriptedModel(), scenario)


@pytest.mark.parametrize(
    ("trader_id", "text", "named"),
    [("nobody", "x", "nobody"), ("anna", "  ", "empty"), ("anna", "x" * 20_001, "20000")],
)
def test_rt_ac25_a_refused_notify_exits_1_and_stores_nothing(
    db: Path, capsys: pytest.CaptureFixture[str], trader_id: str, text: str, named: str
) -> None:
    store = Store.open(db)
    store.add_trader("anna", "hash", NOW)

    assert main(["notify", trader_id, text]) == 1

    assert named in capsys.readouterr().err
    assert store.chats(trader_id) == []
