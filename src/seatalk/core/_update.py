from __future__ import annotations
import logging
from typing import Any

from seatalk.core import Mention
from seatalk.core._bot import Bot, SeaTalkAPIError
from seatalk.core._chat import Chat
from seatalk.core._message import CallbackQuery, Message
from seatalk.core._user import User
from seatalk.core._utils import Accessor, SeatalkObject


# Events (https://open.seatalk.io/docs/list-of-events)
EVENT_VERIFICATION = "event_verification"
NEW_BOT_SUBSCRIBER = "new_bot_subscriber"
MESSAGE_FROM_BOT_SUBSCRIBER = "message_from_bot_subscriber"
INTERACTIVE_MESSAGE_CLICK = "interactive_message_click"
BOT_ADDED_TO_GROUP_CHAT = "bot_added_to_group_chat"
BOT_REMOVED_FROM_GROUP_CHAT = "bot_removed_from_group_chat"
NEW_MENTIONED_MESSAGE_RECEIVED_FROM_GROUP_CHAT = (
    "new_mentioned_message_received_from_group_chat"
)
NEW_MESSAGE_RECEIVED_FROM_THREAD = "new_message_received_from_thread"

logger = logging.getLogger(__name__)


async def _reply_to_message(bot: Bot, message_data: dict[str, Any]) -> Message | None:
    """Message being replied to, or None."""
    reply_to_message_id = message_data.get("quoted_message_id") or None
    if reply_to_message_id is None:
        return None
    try:
        return await bot.get_message(reply_to_message_id)
    except SeaTalkAPIError as e:
        logger.warning("Could not fetch quoted message %s: %s", reply_to_message_id, e)
        return None


class Update(SeatalkObject):
    type: str
    message: Message | None
    callback_query: CallbackQuery | None

    def __init__(
        self,
        update_id: str,
        type: str,
        message: Message | None = None,
        callback_query: CallbackQuery | None = None,
    ):
        self.update_id = update_id
        self.type = type
        self.message = message
        self.callback_query = callback_query

    @classmethod
    async def from_data(cls, d: dict[str, Any], bot: Bot) -> Update | None:
        update = await cls._parse(d, bot)
        if update is not None:
            update.set_bot(bot)
        return update

    @classmethod
    async def _parse(cls, d: dict[str, Any], bot: Bot) -> Update | None:
        data = Accessor(d)
        event_id = data.event_id.unwrap()
        event_type: str = data.event_type.unwrap()
        logger.debug("Received event: %s", d)

        if event_type == MESSAGE_FROM_BOT_SUBSCRIBER:
            message_id = data.event.message.message_id.unwrap()
            date = data.timestamp.unwrap()
            employee_code: str = data.event.employee_code.unwrap()
            seatalk_id = data.event.seatalk_id.unwrap()
            email = data.event.email.unwrap()
            chat = Chat(chat_id=employee_code)
            user = User(seatalk_id, employee_code, email)

            text = (
                data.event.message.text.content.unwrap()
                if data.event.message.tag.unwrap() == "text"
                else None
            )
            reply_to_message = await _reply_to_message(bot, data.event.message.unwrap())
            message = Message(
                message_id,
                date,
                user,
                chat,
                reply_to_message=reply_to_message,
                text=text,
            )
            update = cls(event_id, event_type, message=message)
            return update

        if event_type == NEW_MENTIONED_MESSAGE_RECEIVED_FROM_GROUP_CHAT:
            message_id = data.event.message.message_id.unwrap()
            date = data.timestamp.unwrap()
            group_id = data.event.group_id.unwrap()
            thread_id = data.event.message.thread_id.unwrap()
            chat_id = Chat.join_group_and_thread_id(group_id, thread_id)
            chat = Chat(chat_id)
            employee_code = data.event.message.sender.employee_code.unwrap()
            seatalk_id = data.event.message.sender.seatalk_id.unwrap()
            email = data.event.message.sender.email.unwrap()
            user = User(seatalk_id, employee_code, email)

            is_text = data.event.message.tag.unwrap() == "text"
            text = data.event.message.text.plain_text.unwrap() if is_text else None
            mentions = (
                tuple(
                    Mention.from_dict(m)
                    for m in data.event.message.text.mentioned_list.unwrap()
                )
                if is_text
                else ()
            )
            reply_to_message = await _reply_to_message(bot, data.event.message.unwrap())

            message = Message(
                message_id,
                date,
                user,
                chat,
                reply_to_message=reply_to_message,
                text=text,
                entities=mentions,
            )
            update = cls(event_id, event_type, message=message)
            return update

        if event_type == NEW_MESSAGE_RECEIVED_FROM_THREAD:
            message_id = data.event.message.message_id.unwrap()
            date = (
                data.event.message.message_sent_time.unwrap()
            )  # suddenly this API exposes this extra field
            group_id = data.event.group_id.unwrap()
            # the real payload nests thread_id under message; fall back to the top level
            if "thread_id" in data.event.message.unwrap():
                thread_id = data.event.message.thread_id.unwrap()
            else:
                logger.warning("thread_id not under message, using event.thread_id")
                thread_id = data.event.thread_id.unwrap()
            chat_id = Chat.join_group_and_thread_id(group_id, thread_id)
            chat = Chat(chat_id)
            employee_code = data.event.message.sender.employee_code.unwrap()
            seatalk_id = data.event.message.sender.seatalk_id.unwrap()
            email = data.event.message.sender.email.unwrap()
            user = User(seatalk_id, employee_code, email)

            is_text = data.event.message.tag.unwrap() == "text"
            text = data.event.message.text.plain_text.unwrap() if is_text else None
            mentions = (
                tuple(
                    Mention.from_dict(m)
                    for m in data.event.message.text.mentioned_list.unwrap()
                )
                if is_text
                else ()
            )
            reply_to_message = await _reply_to_message(bot, data.event.message.unwrap())

            message = Message(
                message_id,
                date,
                user,
                chat,
                reply_to_message=reply_to_message,
                text=text,
                entities=mentions,
            )
            update = cls(event_id, event_type, message=message)
            return update

        if event_type == INTERACTIVE_MESSAGE_CLICK:
            group_id = data.event.group_id.unwrap()
            thread_id = data.event.thread_id.unwrap()
            employee_code = data.event.employee_code.unwrap()
            seatalk_id = data.event.seatalk_id.unwrap()
            email = data.event.email.unwrap()
            user = User(seatalk_id, employee_code, email)
            chat_id = (
                Chat.join_group_and_thread_id(group_id, thread_id)
                if group_id
                else employee_code
            )
            chat = Chat(chat_id)
            message_id = data.event.message_id.unwrap()
            message = Message(message_id, 0, User(""), chat)  # dummy message
            value = data.event.value.unwrap()

            callback_query = CallbackQuery(from_user=user, message=message, data=value)
            update = cls(event_id, event_type, callback_query=callback_query)
            return update

        # if event_type == NEW_BOT_SUBSCRIBER:
        # if event_type == BOT_ADDED_TO_GROUP_CHAT:
        # if event_type == BOT_REMOVED_FROM_GROUP_CHAT:
        else:
            logger.warning("Unknown event type: %s", event_type)
            return None

    @property
    def effective_user(self) -> User | None:
        if self.message:
            return self.message.from_user
        if self.callback_query:
            return self.callback_query.from_user
        return None

    @property
    def effective_chat(self) -> Chat | None:
        if self.message:
            return self.message.chat
        if self.callback_query:
            return self.callback_query.message.chat
        return None
