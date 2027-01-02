import contextvars
import logging
from typing import Any

import aiohttp

from seatalk.core._cards import Card, build_card_message
from seatalk.core._chat import Chat
from seatalk.core._entities import Mention
from seatalk.core._message import Message
from seatalk.core._user import User
from seatalk.core._utils import Accessor
from seatalk.core.constants import ParseMode


# Endpoints
ACCESS_TOKEN = "https://openapi.seatalk.io/auth/app_access_token"
SEND_MESSAGE_TO_BOT_USER_URL = "https://openapi.seatalk.io/messaging/v2/single_chat"
SEND_MESSAGE_TO_GROUP_CHAT_URL = "https://openapi.seatalk.io/messaging/v2/group_chat"
UPDATE_MESSAGE_URL = "https://openapi.seatalk.io/messaging/v2/update"
GROUP_CHAT_TYPING_URL = "https://openapi.seatalk.io/messaging/v2/group_chat_typing"
SINGLE_CHAT_TYPING_URL = "https://openapi.seatalk.io/messaging/v2/single_chat_typing"
GET_MESSAGE_BY_MESSAGE_ID_URL = (
    "https://openapi.seatalk.io/messaging/v2/get_message_by_message_id"
)
GET_EMPLOYEE_CODE_WITH_EMAIL = (
    "https://openapi.seatalk.io/contacts/v2/get_employee_code_with_email"
)

logger = logging.getLogger(__name__)

# How many quoted messages deep the current fetch is, so reply chains can't loop.
_quote_depth: contextvars.ContextVar[int] = contextvars.ContextVar(
    "quote_depth", default=0
)
MAX_QUOTE_DEPTH = 16


class SeaTalkAPIError(Exception):
    """An API call returned a non-zero code."""

    def __init__(self, code: int, message: str):
        super().__init__(f"SeaTalk API error {code}: {message}")
        self.code = code
        self.message = message


class Bot:
    session: aiohttp.ClientSession = None  # pyright: ignore[reportAssignmentType] (treat as not-nullable for ease of typing)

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
        reply_to_message_id: str | None = None,
    ) -> Message:
        data: dict[str, Any] = {
            "message": build_card_message(text, card, parse_mode, reply_to_message_id)
        }
        url = self._set_recipient(chat_id, data)

        body = await self.send(url, data)
        message = Message(
            message_id=body["message_id"],
            date=0,  # the send response has no timestamp
            chat=Chat(chat_id),
            # TODO: app id != seatalk id
            from_user=User(seatalk_id=self.app_id),  # the bot itself
            text=text,
        )
        message.set_bot(self)
        return message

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
            "message": build_card_message(text, card, parse_mode),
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

    async def send_typing(self, chat_id: str) -> None:
        """Show the "Typing..." indicator in the chat."""
        data: dict[str, Any] = {}
        if Chat.is_employee_code(chat_id):
            data["employee_code"] = chat_id
            url = SINGLE_CHAT_TYPING_URL
        else:
            group_id, thread_id = Chat.get_group_and_thread_id(chat_id)
            data["group_id"] = group_id
            if thread_id:
                data["thread_id"] = thread_id
            url = GROUP_CHAT_TYPING_URL

        body = await self.send(url, data)
        if body["code"] != 0:
            raise SeaTalkAPIError(body["code"], body.get("message", ""))

    async def get_message(self, message_id: str) -> Message:
        """Fetch a message by id, returning a Message with chat None."""
        await self.create_session_if_necessary()

        r = await self.session.get(
            GET_MESSAGE_BY_MESSAGE_ID_URL, params={"message_id": message_id}
        )
        body: dict[str, Any] = await r.json()
        if body["code"] == 100:
            await self.refresh_session()
            r = await self.session.get(
                GET_MESSAGE_BY_MESSAGE_ID_URL, params={"message_id": message_id}
            )
            body = await r.json()
        logger.debug("API response: %s", body)
        if body["code"] != 0:
            raise SeaTalkAPIError(body["code"], body.get("message", ""))
        data = Accessor(body)
        message_id = data.message_id.unwrap()
        date = data.message_sent_time.unwrap()
        seatalk_id = data.sender.seatalk_id.unwrap()
        employee_code = data.sender.employee_code.unwrap()
        email = data.sender.email.unwrap()
        user = User(seatalk_id, employee_code, email)

        is_text = data.tag.unwrap() == "text"
        text = data.text.plain_text.unwrap() if is_text else None
        mentions = (
            tuple(Mention.from_dict(m) for m in data.text.mentioned_list.unwrap())
            if is_text
            else ()
        )
        reply_to_message_id = data.quoted_message_id.unwrap() or None
        reply_to_message = None
        depth = _quote_depth.get()
        if reply_to_message_id is not None and depth < MAX_QUOTE_DEPTH:
            token = _quote_depth.set(depth + 1)
            try:
                reply_to_message = await self.get_message(reply_to_message_id)
            finally:
                _quote_depth.reset(token)

        message = Message(
            message_id,
            date,
            user,
            text=text,
            reply_to_message=reply_to_message,
            entities=mentions,
        )
        message.set_bot(self)
        return message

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
