# pyright: reportAny=false
from __future__ import annotations

import abc
import logging
from enum import IntEnum
from typing import Any, override

import aiohttp

logger = logging.getLogger(__name__)


class Accessor:
    """Helper class to access nested dicts more cleanly."""

    def __init__(self, obj: Any):
        self._obj = obj

    def __getattr__(self, name: str) -> Accessor:
        return Accessor(self._obj[name])

    def unwrap(self) -> Any:
        return self._obj


class ParseMode(IntEnum):
    """Formatting of a message's text in SeaTalk format code."""

    MARKDOWN = 1
    PLAIN = 2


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

# Endpoints
ACCESS_TOKEN = "https://openapi.seatalk.io/auth/app_access_token"
SEND_MESSAGE_TO_BOT_USER_URL = "https://openapi.seatalk.io/messaging/v2/single_chat"
SEND_MESSAGE_TO_GROUP_CHAT_URL = "https://openapi.seatalk.io/messaging/v2/group_chat"
UPDATE_MESSAGE_URL = "https://openapi.seatalk.io/messaging/v2/update"
GET_EMPLOYEE_CODE_WITH_EMAIL = (
    "https://openapi.seatalk.io/contacts/v2/get_employee_code_with_email"
)


class Chat:
    @staticmethod
    def is_employee_code(chat_id: str) -> bool:
        return chat_id.isdigit()

    @staticmethod
    def join_group_and_thread_id(group_id: str, thread_id: str) -> str:
        if thread_id:
            return f"{group_id}/{thread_id}"
        return group_id

    @staticmethod
    def get_group_and_thread_id(chat_id: str) -> tuple[str, str]:
        if "/" in chat_id:
            return tuple(chat_id.split("/"))  # pyright: ignore[reportReturnType] (we know this will return a tuple of two strings)
        return chat_id, ""

    chat_id: str

    def __init__(self, chat_id: str):
        self.chat_id = chat_id

    @property
    def id(self) -> str:
        return self.chat_id


class User:
    # user_id: str # keep it strict now
    seatalk_id: str
    employee_code: str | None
    email: str | None

    def __init__(
        self,
        seatalk_id: str,
        employee_code: str | None = None,
        email: str | None = None,
    ):
        self.seatalk_id = seatalk_id
        self.employee_code = employee_code
        self.email = email

    @property
    def user_id(self) -> str:
        assert self.employee_code is not None
        return self.employee_code


def _reply_to_message_id(message_data: dict[str, Any]) -> str | None:
    """Id of the message being replied to, or None. Empty/missing means "not a reply"."""
    return message_data.get("quoted_message_id") or None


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


class Update:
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
    def from_data(cls, d: dict[str, Any]) -> Update | None:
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
            # text = message_data['text']['content'] if message_data['tag'] == 'text' else None
            # reply_to_message = Message(rtmi) if (rtmi := message_data['quoted_message_id']) else None
            reply_to_message = None
            message = Message(
                message_id,
                date,
                chat,
                user,
                reply_to_message=reply_to_message,
                text=text,
                reply_to_message_id=_reply_to_message_id(data.event.message.unwrap()),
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

            text = (
                data.event.message.text.plain_text.unwrap()
                if data.event.message.tag.unwrap() == "text"
                else None
            )
            # reply_to_message = Message(rtmi) if (rtmi := message_data['quoted_message_id']) else None
            reply_to_message = None
            message = Message(
                message_id,
                date,
                chat,
                user,
                reply_to_message=reply_to_message,
                text=text,
                reply_to_message_id=_reply_to_message_id(data.event.message.unwrap()),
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
            text = (
                data.event.message.text.plain_text.unwrap()
                if data.event.message.tag.unwrap() == "text"
                else None
            )
            # reply_to_message = Message(rtmi) if (rtmi := message_data['quoted_message_id']) else None
            reply_to_message = (
                None  # will break, need to rethink Message compulsory fields
            )
            message = Message(
                message_id,
                date,
                chat,
                user,
                reply_to_message=reply_to_message,
                text=text,
                reply_to_message_id=_reply_to_message_id(data.event.message.unwrap()),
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
            message = Message(message_id, 0, chat, User(""))  # dummy message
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


class Bot:
    session: aiohttp.ClientSession = (
        None  # pyright: ignore[reportAssignmentType] (treat as not-nullable for ease of typing)
    )

    def __init__(self, app_id: str, app_secret: str):
        self.app_id: str = app_id
        self.app_secret: str = app_secret

    async def create_session_if_necessary(self):
        if self.session is None:  # pyright: ignore[reportUnnecessaryComparison]
            self.session = aiohttp.ClientSession()
            await self.refresh_session()

    async def refresh_session(self):
        assert self.session is not None
        access_token = await self._get_access_token()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {access_token}",
            }
        )

    async def _get_access_token(self) -> str:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                ACCESS_TOKEN,
                json={
                    "app_id": self.app_id,
                    "app_secret": self.app_secret,
                },
            ) as r:
                return (await r.json())["app_access_token"]

    async def send(self, url: str, data: dict[str, Any]) -> dict[str, Any]:
        await self.create_session_if_necessary()

        r = await self.session.post(url, json=data)
        if (await r.json())["code"] == 100:
            await self.refresh_session()
            r = await self.session.post(url, json=data)
        body: dict[str, Any] = await r.json()
        logger.debug("API response: %s", body)
        return body

    @staticmethod
    def _build_card_message(
        text: str | None, card: Card | None, parse_mode: ParseMode = ParseMode.PLAIN
    ) -> dict[str, Any]:
        """Text-only messages are sent as a card with a single description, since
        only card messages can be updated. If both are given, the text goes first."""
        if text is None and card is None:
            raise ValueError("Either text or card must be given")
        elements: list[CardElement] = []
        if text is not None:
            elements.append(Description(text, parse_mode))
        if card is not None:
            elements.extend(card.elements)
        return Card(elements).encode()

    @staticmethod
    def _set_recipient(chat_id: str, data: dict[str, Any]) -> str:
        """Add the recipient fields to the request, returns the send url."""
        if Chat.is_employee_code(chat_id):
            data["employee_code"] = chat_id
            return SEND_MESSAGE_TO_BOT_USER_URL
        group_id, thread_id = Chat.get_group_and_thread_id(chat_id)
        data["group_id"] = group_id
        data["message"]["thread_id"] = thread_id
        return SEND_MESSAGE_TO_GROUP_CHAT_URL

    async def send_message(
        self,
        chat_id: str,
        text: str | None = None,
        card: Card | None = None,
        parse_mode: ParseMode = ParseMode.PLAIN,
    ) -> Message:
        data: dict[str, Any] = {
            "message": self._build_card_message(text, card, parse_mode)
        }
        url = self._set_recipient(chat_id, data)

        body = await self.send(url, data)
        return Message(
            message_id=body["message_id"],
            date=0,  # the send response has no timestamp
            chat=Chat(chat_id),
            from_user=User(seatalk_id=self.app_id),  # the bot itself
            text=text,
        )

    async def edit_message(
        self,
        chat_id: str,
        message_id: str,
        text: str | None = None,
        card: Card | None = None,
        parse_mode: ParseMode = ParseMode.PLAIN,
    ):
        data: dict[str, Any] = {
            "message_id": message_id,
            "message": self._build_card_message(text, card, parse_mode),
        }
        self._set_recipient(chat_id, data)

        return await self.send(UPDATE_MESSAGE_URL, data)

    async def send_image(self, chat_id: str, image: str):
        data: dict[str, Any] = {
            "message": {
                "tag": "image",
                "image": {
                    "content": image,
                },
            },
        }
        if Chat.is_employee_code(chat_id):
            data["employee_code"] = chat_id
            url = SEND_MESSAGE_TO_BOT_USER_URL
        else:
            group_id, thread_id = Chat.get_group_and_thread_id(chat_id)
            data["group_id"] = group_id
            data["message"]["thread_id"] = thread_id
            url = SEND_MESSAGE_TO_GROUP_CHAT_URL

        await self.send(url, data)

    # async def get_user_by_emails(self, emails: list[str]) -> list[User]:
    #     await self.create_session_if_necessary()
    #     data = {"emails": emails}
    #     r = await self.session.post(GET_EMPLOYEE_CODE_WITH_EMAIL, json=data)
    #     print(await r.json())  # debug
    #     employees: list[Any] = (await r.json())["employees"]
    #     print(employees)  # debug
    #
    #     if employees[0]["code"] == 3000:
    #         return []
    #
    #     users: list[User] = []
    #     for employee in employees:
    #         seatalk_id = (
    #             0,
    #         )  # employee['seatalk_id'] this api doesn't provide seatalk_id...
    #         employee_code = employee["employee_code"]
    #         email = employee["email"]
    #         user = User(seatalk_id, employee_code, email)
    #         users.append(user)
    #     return users


class CardElement(abc.ABC):
    # tag required by API
    name: str = None  # pyright: ignore[reportAssignmentType]

    def __init_subclass__(cls):
        super().__init_subclass__()
        if cls.name is None:  # pyright: ignore[reportUnnecessaryComparison]
            raise TypeError(f"{cls.__name__} must define name")

    def encode(self) -> dict[str, Any] | list[Any]: ...


class Title(CardElement):
    name = "title"

    def __init__(self, text: str):
        self.text = text

    @override
    def encode(self):
        return {
            "text": self.text,
        }


class Description(CardElement):
    name = "description"

    def __init__(self, text: str, parse_mode: ParseMode = ParseMode.PLAIN):
        self.text = text
        self.format = parse_mode

    @override
    def encode(self):
        return {
            "format": self.format,
            "text": self.text,
        }


class Button(CardElement):
    """Similar to telegram.InlineKeyboardButton.
    Exactly one of the optional fields must be used to specify type of the button."""

    name = "button"

    def __init__(
        self, text: str, url: str | None = None, callback_data: str | None = None
    ):
        if bool(url) + bool(callback_data) != 1:
            raise Exception("Exactly one of the optional fields must be specified.")
        self.text = text
        self.url = url
        self.callback_data = callback_data

    @override
    def encode(self):
        if self.url is not None:
            return {
                "button_type": "redirect",
                "text": self.text,
                # Currently link on both mobile and desktop will be same
                "mobile_link": {
                    "type": "web",
                    "path": self.url,
                },
                "desktop_link": {
                    "type": "web",
                    "path": self.url,
                },
            }
        return {
            "button_type": "callback",
            "text": self.text,
            "value": self.callback_data,
        }


class Image(CardElement):
    name = "image"

    def __init__(self, content: str):
        self.content = content

    @override
    def encode(self):
        return {
            "content": self.content,
        }


class ButtonGroup(CardElement):
    name = "button_group"

    def __init__(self, buttons: list[Button]):
        self.buttons = buttons

    @override
    def encode(self):
        return [button.encode() for button in self.buttons]


class Card:
    def __init__(self, elements: list[CardElement]):
        self.elements = elements

    def encode(self):
        return {
            "tag": "interactive_message",
            "interactive_message": {
                "elements": [
                    {
                        "element_type": element.name,
                        element.name: element.encode(),
                    }
                    for element in self.elements
                ],
            },
        }
