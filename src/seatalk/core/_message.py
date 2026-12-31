from __future__ import annotations

from typing import Any

from seatalk.core._cards import Card
from seatalk.core._chat import Chat
from seatalk.core._user import User
from seatalk.core._utils import SeatalkObject
from seatalk.core.constants import ParseMode


class Message(SeatalkObject):
    message_id: str
    from_user: User
    chat: Chat
    reply_to_message_id: str | None

    def __init__(
        self,
        message_id: str,
        date: int,
        chat: Chat,
        from_user: User,
        reply_to_message: Message | None = None,
        text: str | None = None,
        reply_to_message_id: str | None = None,
    ):
        self.message_id = message_id
        self.date = int  # todo make dt object
        self.chat = chat
        self.from_user = from_user
        self.reply_to_message = reply_to_message
        self.text = text
        self.reply_to_message_id = reply_to_message_id

    async def reply(
        self,
        text: str | None = None,
        card: Card | None = None,
        parse_mode: ParseMode = ParseMode.PLAIN,
    ) -> Message:
        """Send a message to the same chat as this message."""
        return await self.get_bot().send_message(
            self.chat.id, text=text, card=card, parse_mode=parse_mode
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
