from enum import IntEnum, StrEnum


class ParseMode(IntEnum):
    """Formatting of a message's text in SeaTalk format code."""

    MARKDOWN = 1
    PLAIN = 2


class ChatAction(StrEnum):
    """Only the typing action, matches python-telegram-bot's ChatAction."""

    TYPING = "typing"
