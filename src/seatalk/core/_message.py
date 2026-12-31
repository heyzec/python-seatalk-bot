from __future__ import annotations

from typing import Any

from seatalk.core._cards import Card
from seatalk.core._chat import Chat
from seatalk.core._entities import Entity
from seatalk.core._user import User
from seatalk.core._utils import SeatalkObject
from seatalk.core.constants import ParseMode


class Message(SeatalkObject):
    message_id: str
    from_user: User

    def __init__(
        self,
        message_id: str,
        date: int,
        from_user: User,
        chat: Chat | None = None,
        reply_to_message: Message | None = None,
        text: str | None = None,
        entities: tuple[Entity, ...] | None = None,
    ):
        self.message_id = message_id
        self.date = int  # todo make dt object
        self._chat = chat
        self.from_user = from_user
        self.text = text
        self.entities = entities
        self.reply_to_message: Message | None = reply_to_message

        if chat is not None:
            self.inject_chat()

    # The get_message API does not return chat id, so we allow creating
    # Message with null Chat. Assume that a chain of messages replies
    # must be in the same chat, then use injection.

    @property
    def chat(self):
        """Safely access chat object of this message."""
        assert self._chat is not None
        return self._chat

    def inject_chat(self):
        """Recursively inject chat to reply chain."""
        if self.reply_to_message is not None:
            self.reply_to_message._chat = self.chat
            self.reply_to_message.inject_chat()

    async def reply(
        self,
        text: str | None = None,
        card: Card | None = None,
        parse_mode: ParseMode = ParseMode.PLAIN,
    ) -> Message:
        """Send a message to the same chat as this message."""
        return await self.get_bot().send_message(
            self.chat.id,
            text=text,
            card=card,
            parse_mode=parse_mode,
            reply_to_message_id=self.message_id,
        )

    async def edit_text(
        self,
        text: str | None = None,
        card: Card | None = None,
        parse_mode: ParseMode = ParseMode.PLAIN,
    ) -> dict[str, Any]:
        """Replace this message's content through the bot's edit endpoint."""
        return await self.get_bot().edit_message(
            self.chat.id, self.message_id, text=text, card=card, parse_mode=parse_mode
        )


class CallbackQuery(SeatalkObject):
    def __init__(self, from_user: User, message: Message, data: str):
        self.from_user = from_user
        self.message = message
        self.data = data
