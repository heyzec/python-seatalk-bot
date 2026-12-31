from __future__ import annotations

from seatalk.core._chat import Chat
from seatalk.core._user import User


class Message:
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


class CallbackQuery:
    def __init__(self, from_user: User, message: Message, data: str):
        self.from_user = from_user
        self.message = message
        self.data = data
