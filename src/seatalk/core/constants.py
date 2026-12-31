from enum import IntEnum


class ParseMode(IntEnum):
    """Formatting of a message's text in SeaTalk format code."""

    MARKDOWN = 1
    PLAIN = 2
