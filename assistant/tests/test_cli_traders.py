"""`asst trader` (`A0-runtime` AC-1, AC-2, AC-3, AC-36)."""

import getpass
from datetime import UTC, datetime
from pathlib import Path

import pytest

from assistant.adapters.store import Store
from assistant.domain.passwords import Scrypt
from assistant.entrypoints.cli import main

PASSWORDS = Scrypt(n=16, p=1)
PASSWORD = "twelve-chars"  # exactly the minimum


@pytest.fixture
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "assistant.sqlite3"
    monkeypatch.setenv("ASSISTANT_DB", str(path))
    return path


@pytest.fixture
def typed(monkeypatch: pytest.MonkeyPatch):
    """What the admin types at the password prompts; returns the prompts shown."""

    def answer(*passwords: str) -> list[str]:
        prompts: list[str] = []
        answers = iter(passwords)

        def ask(prompt: str = "") -> str:
            prompts.append(prompt)
            return next(answers)

        monkeypatch.setattr(getpass, "getpass", ask)
        return prompts

    return answer


def asst(*argv: str) -> int:
    return main(list(argv), passwords=PASSWORDS)


def verifies(db: Path, trader_id: str, password: str) -> bool:
    return PASSWORDS.verify(password, Store.open(db).password_hash(trader_id))


def test_rt_ac1_add_asks_twice_without_echo_and_creates_the_trader(db: Path, typed) -> None:
    prompts = typed(PASSWORD, PASSWORD)

    assert asst("trader", "add", "anna_1-b") == 0

    assert len(prompts) == 2
    assert verifies(db, "anna_1-b", PASSWORD)
    assert not verifies(db, "anna_1-b", "other-password")


def test_passwords_are_stored_as_a_salted_hash(db: Path, typed) -> None:
    typed(PASSWORD, PASSWORD, PASSWORD, PASSWORD)

    asst("trader", "add", "anna")
    asst("trader", "add", "boris")

    hashes = [Store.open(db).password_hash(t) for t in ["anna", "boris"]]
    assert hashes[0] != hashes[1]
    assert all(PASSWORD not in h for h in hashes)


@pytest.mark.parametrize(
    ("trader_id", "first", "second", "problem"),
    [
        ("Anna", PASSWORD, PASSWORD, "trader ID"),
        ("a" * 65, PASSWORD, PASSWORD, "trader ID"),
        ("anna\n", PASSWORD, PASSWORD, "trader ID"),
        ("", PASSWORD, PASSWORD, "trader ID"),
        ("anna", PASSWORD, PASSWORD + "x", "differ"),
        ("anna", "eleven-char", "eleven-char", "12 characters"),
    ],
)
def test_rt_ac2_add_refuses_a_bad_id_or_password_and_creates_nothing(
    db: Path, typed, capsys: pytest.CaptureFixture[str], trader_id, first, second, problem
) -> None:
    typed(first, second)

    assert asst("trader", "add", trader_id) == 1

    out = capsys.readouterr()
    assert problem in out.err
    assert first not in out.out + out.err
    assert Store.open(db).trader(trader_id) is None


def test_rt_ac2_add_refuses_an_existing_trader_and_keeps_its_password(
    db: Path, typed, capsys: pytest.CaptureFixture[str]
) -> None:
    typed(PASSWORD, PASSWORD, "another-password", "another-password")
    asst("trader", "add", "anna")

    assert asst("trader", "add", "anna") == 1

    assert "exists" in capsys.readouterr().err
    assert verifies(db, "anna", PASSWORD)


def test_rt_ac3_set_password_replaces_the_password_and_ends_the_sessions(db: Path, typed) -> None:
    typed(PASSWORD, PASSWORD, "another-password", "another-password")
    asst("trader", "add", "anna")
    Store.open(db).add_session("h1", "anna", datetime(2026, 1, 1, tzinfo=UTC))

    assert asst("trader", "set-password", "anna") == 0

    assert verifies(db, "anna", "another-password")
    assert not verifies(db, "anna", PASSWORD)
    assert Store.open(db).session("h1") is None


@pytest.mark.parametrize(
    ("trader_id", "first", "second", "problem"),
    [
        ("boris", PASSWORD, PASSWORD, "no trader"),
        ("anna", "another-password", "another-passwore", "differ"),
        ("anna", "short", "short", "12 characters"),
    ],
)
def test_set_password_refuses_and_changes_nothing(
    db: Path, typed, capsys: pytest.CaptureFixture[str], trader_id, first, second, problem
) -> None:
    typed(PASSWORD, PASSWORD, first, second)
    asst("trader", "add", "anna")

    assert asst("trader", "set-password", trader_id) == 1

    assert problem in capsys.readouterr().err
    assert verifies(db, "anna", PASSWORD)


def test_rt_ac36_set_user_profile_stores_the_id(db: Path, typed) -> None:
    typed(PASSWORD, PASSWORD)
    asst("trader", "add", "anna")

    assert asst("trader", "set-user-profile", "anna", "uprof_01ab") == 0

    assert Store.open(db).trader("anna").user_profile_id == "uprof_01ab"


@pytest.mark.parametrize(
    ("trader_id", "profile", "problem"),
    [("anna", "profile_01ab", "uprof_"), ("boris", "uprof_01ab", "no trader")],
)
def test_rt_ac36_set_user_profile_refuses_with_exit_1(
    db: Path, typed, capsys: pytest.CaptureFixture[str], trader_id, profile, problem
) -> None:
    typed(PASSWORD, PASSWORD)
    asst("trader", "add", "anna")

    assert asst("trader", "set-user-profile", trader_id, profile) == 1

    assert problem in capsys.readouterr().err
    assert Store.open(db).trader("anna").user_profile_id is None
