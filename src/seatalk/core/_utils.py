from __future__ import annotations
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from seatalk.core._bot import Bot


class Accessor:
    """Helper class to access nested dicts more cleanly."""

    def __init__(self, obj: Any):
        self._obj = obj

    def __getattr__(self, name: str) -> Accessor:
        return Accessor(self._obj[name])

    def unwrap(self) -> Any:
        return self._obj


class SeatalkObject:
    _bot: Bot | None = None

    def set_bot(self, bot: Bot | None) -> None:
        """Set the bot on this object and on every nested SeatalkObject object."""
        self._bot = bot
        for value in vars(self).values():
            if isinstance(value, SeatalkObject):
                value.set_bot(bot)

    def get_bot(self) -> Bot:
        if self._bot is None:
            raise RuntimeError(
                "This object has no bot associated with it. Shortcuts cannot be used."
            )
        return self._bot
