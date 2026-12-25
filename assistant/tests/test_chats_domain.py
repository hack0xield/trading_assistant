"""The chat's title (A0-runtime AC-9)."""

from assistant.domain.chats import chat_title


def test_rt_ac9_the_title_is_the_first_60_characters_of_the_message() -> None:
    assert chat_title("я" * 60 + "tail") == "я" * 60
    assert chat_title("short") == "short"
