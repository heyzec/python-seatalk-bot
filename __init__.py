# pyright: reportAny=false

from __future__ import annotations
from typing import Any, Callable
from collections.abc import Awaitable
from typing_extensions import override

import re
import abc
import hashlib
import json
import threading
import asyncio

import aiohttp

from flask import Flask, request
import waitress

class Accessor:
    """Helper class to access nested dicts more cleanly."""
    def __init__(self, obj: Any):
        self._obj = obj

    def __getattr__(self, name: str) -> Accessor:
        return Accessor(self._obj[name])

    def unwrap(self) -> Any:
        return self._obj

# Events (https://open.seatalk.io/docs/list-of-events)
EVENT_VERIFICATION = "event_verification"
NEW_BOT_SUBSCRIBER = "new_bot_subscriber"
MESSAGE_FROM_BOT_SUBSCRIBER = "message_from_bot_subscriber"
INTERACTIVE_MESSAGE_CLICK = "interactive_message_click"
BOT_ADDED_TO_GROUP_CHAT = "bot_added_to_group_chat"
BOT_REMOVED_FROM_GROUP_CHAT = "bot_removed_from_group_chat"
NEW_MENTIONED_MESSAGE_RECEIVED_FROM_GROUP_CHAT = "new_mentioned_message_received_from_group_chat"
NEW_MESSAGE_RECEIVED_FROM_THREAD = "new_message_received_from_thread"

# Endpoints
ACCESS_TOKEN = "https://openapi.seatalk.io/auth/app_access_token"
SEND_MESSAGE_TO_BOT_USER_URL = "https://openapi.seatalk.io/messaging/v2/single_chat"
SEND_MESSAGE_TO_GROUP_CHAT_URL = "https://openapi.seatalk.io/messaging/v2/group_chat"
GET_EMPLOYEE_CODE_WITH_EMAIL = "https://openapi.seatalk.io/contacts/v2/get_employee_code_with_email"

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
            return tuple(chat_id.split('/'))  # pyright: ignore[reportReturnType] (we know this will return a tuple of two strings)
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

    def __init__(self, seatalk_id: str, employee_code: str | None = None, email: str | None = None):
        self.seatalk_id = seatalk_id
        self.employee_code = employee_code
        self.email = email

    @property
    def user_id(self) -> str:
        assert self.employee_code is not None
        return self.employee_code

class Message:
    message_id: str
    from_user: User

    def __init__(self, message_id: str, date: int, chat: Chat, from_user: User, reply_to_message: Message | None = None, text: str | None = None):
        self.message_id = message_id
        self.date = int # todo make dt object
        self.chat = chat
        self.from_user = from_user
        self.reply_to_message = reply_to_message
        self.text = text

class Update:
    type: str
    message: Message | None

    def __init__(self, update_id: str, type: str, message: Message | None = None):
        self.update_id = update_id
        self.type = type
        self.message = message

    @classmethod
    def from_data(cls, d: dict[str, Any]) -> Update | None:
        data = Accessor(d)
        event_type: str = data.event_type.unwrap()
        print(d)

        if event_type == MESSAGE_FROM_BOT_SUBSCRIBER:
            message_id = data.event.message.message_id.unwrap()
            date = data.timestamp.unwrap()
            employee_code: str = data.event.employee_code.unwrap()
            seatalk_id = data.event.seatalk_id.unwrap()
            email = data.event.email.unwrap()
            chat = Chat(chat_id=employee_code)
            user = User(seatalk_id, employee_code, email)

            text = data.event.message.text.content.unwrap() if data.event.message.tag.unwrap() == 'text' else None
            # text = message_data['text']['content'] if message_data['tag'] == 'text' else None
            # reply_to_message = Message(rtmi) if (rtmi := message_data['quoted_message_id']) else None
            reply_to_message = None
            message = Message(message_id, date, chat, user,
                              reply_to_message=reply_to_message,
                              text=text)
            event_id = data.event_id.unwrap()
            update = cls(event_id, event_type,
                            message=message)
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

            text = data.event.message.text.plain_text.unwrap() if data.event.message.tag.unwrap() == 'text' else None
            # reply_to_message = Message(rtmi) if (rtmi := message_data['quoted_message_id']) else None
            reply_to_message = None
            message = Message(message_id, date, chat, user,
                            reply_to_message=reply_to_message,
                            text=text)
            event_id = data.event_id.unwrap()
            update = cls(event_id, event_type,
                            message=message)
            return update

        if event_type == NEW_MESSAGE_RECEIVED_FROM_THREAD:
            message_id = data.event.message.message_id.unwrap()
            date = data.event.message.message_sent_time.unwrap() # suddenly this API exposes this extra field
            group_id = data.event.group_id.unwrap()
            thread_id = data.event.thread_id.unwrap()
            chat_id = Chat.join_group_and_thread_id(group_id, thread_id)
            chat = Chat(chat_id)
            employee_code = data.event.message.sender.employee_code.unwrap()
            seatalk_id = data.event.message.sender.seatalk_id.unwrap()
            email = data.event.message.sender.email.unwrap()
            user = User(seatalk_id, employee_code, email)
            text = data.event.message.text.plain_text.unwrap() if data.event.message.tag.unwrap() == 'text' else None
            # reply_to_message = Message(rtmi) if (rtmi := message_data['quoted_message_id']) else None
            reply_to_message = None # will break, need to rethink Message compulsory fields
            message = Message(message_id, date, chat, user,
                            reply_to_message=reply_to_message,
                            text=text)
            event_id = data.event_id.unwrap()
            update = cls(event_id, event_type,
                            message=message)
            return update

        # if event_type == NEW_BOT_SUBSCRIBER:
        # if event_type == INTERACTIVE_MESSAGE_CLICK:
        # if event_type == BOT_ADDED_TO_GROUP_CHAT:
        # if event_type == BOT_REMOVED_FROM_GROUP_CHAT:
        else:
            print("Unknown event type:", event_type)
            return None

        # return event

class BaseFilter(abc.ABC):
    def __and__(self, other: BaseFilter) -> BaseFilter:
        raise NotImplementedError("Filter combination not implemented yet")

    def __or__(self, other: BaseFilter) -> BaseFilter:
        raise NotImplementedError("Filter combination not implemented yet")

    @abc.abstractmethod
    def filter(self, event: Update) -> bool:
        ...

class Regex(BaseFilter):
    def __init__(self, pattern: str):
        self.pattern = re.compile(pattern)

    @override
    def filter(self, event: Update) -> bool:
        if event.message is None or event.message.text is None:
            return False
        return bool(self.pattern.search(event.message.text))


Callback = Callable[["Update", "CallbackContext"], Awaitable[None]]

class BaseHandler(abc.ABC):
    app_name: str
    callback: Callback

    @abc.abstractmethod
    def check_update(self, update: Update) -> None | Update:
        ...


class MessageHandler(BaseHandler):
    def __init__(self, filter: BaseFilter, callback: Callback): # no filters for now
        self.filter = filter
        self.callback = callback

    @override
    def check_update(self, update: Update) -> None | Update:
        if update.message is None:
            return None
        if not self.filter.filter(update):
            return None
        return update

class CommandHandler(BaseHandler):
    def __init__(self, command: str, callback: Callback):
        self.command = command
        self.callback = callback

    @override
    def check_update(self, update: Update) -> Update | None:
        if update.message is None:
            return None

        regex = r"^(@" + re.escape(self.app_name) + r" )?/" + re.escape(self.command)
        match = re.search(regex, update.message.text or "")

        if not match:
            return None
        return update

class Bot:
    session: aiohttp.ClientSession = None  # pyright: ignore[reportAssignmentType] (treat as not-nullable for ease of typing)

    def __init__(self, app_id: str, app_secret: str):
        self.app_id = app_id
        self.app_secret = app_secret

    # TODO: Remove this method once we use an async server (not waitress)
    # aiohttp Session objects can only be used in the event loop they were created in
    async def create_session(self):
        if self.session is not None: # pyright: ignore[reportUnnecessaryComparison]
            await self.session.close()
        self.session = aiohttp.ClientSession()
        await self.refresh_session()

    async def refresh_session(self):
        assert self.session is not None
        access_token = await self._get_access_token()
        self.session.headers.update({
            "Authorization": f"Bearer {access_token}",
        })

    async def _get_access_token(self) -> str:
        async with aiohttp.ClientSession() as session:
            async with session.post(ACCESS_TOKEN, json={
                "app_id": self.app_id,
                "app_secret": self.app_secret,
            }) as r:
                return (await r.json())['app_access_token']

    async def send_message(self, chat_id: str, text: str):
        await self.create_session()
        data: dict[str, Any] = {
            'message': {
                'tag': 'text',
                'text': {
                    'format': 1, # markdown
                    'content': text,
                },
            },
        }
        print(data)
        if Chat.is_employee_code(chat_id):
            print("Sending message to bot user with employee code:", chat_id)
            data['employee_code'] = chat_id
            url = SEND_MESSAGE_TO_BOT_USER_URL
        else:
            print("Sending message to group chat with chat_id:", chat_id)
            group_id, thread_id = Chat.get_group_and_thread_id(chat_id)
            data['group_id'] = group_id
            data['message']['thread_id'] = thread_id
            url = SEND_MESSAGE_TO_GROUP_CHAT_URL

        r = await self.session.post(url, json=data)
        if (await r.json())['code'] == 100:
            await self.refresh_session()
            r = await self.session.post(url, json=data)
        print(await r.json()) # debug

    async def send_image(self, chat_id: str, image: str):
        await self.create_session()
        # b = base64.b64encode(image.read()).decode()
        data: dict[str, Any] = {
            'message': {
                'tag': 'image',
                'image': {
                    'content': image,
                },
            },
        }
        if Chat.is_employee_code(chat_id):
            data['employee_code'] = chat_id
            url = SEND_MESSAGE_TO_BOT_USER_URL
        else:
            group_id, thread_id = Chat.get_group_and_thread_id(chat_id)
            data['group_id'] = group_id
            data['message']['thread_id'] = thread_id
            url = SEND_MESSAGE_TO_GROUP_CHAT_URL

        r = await self.session.post(url, json=data)
        if (await r.json())['code'] == 100:
            await self.refresh_session()
            r = await self.session.post(url, json=data)
        print(await r.json()) # debug

    async def get_user_by_emails(self, emails: list[str]) -> list[User]:
        await self.create_session()
        data = {
            "emails": emails
        }
        r = await self.session.post(GET_EMPLOYEE_CODE_WITH_EMAIL, json=data)
        print(await r.json()) # debug
        employees: list[Any] = (await r.json())['employees']
        print(employees) # debug

        if employees[0]['code'] == 3000:
            return []

        users: list[User] = []
        for employee in employees:
            user_id = employee['employee_code']
            user = User(user_id)
            user.email = employee['email']
            users.append(user)
        return users

class CallbackContext:
    bot: Bot
    user_data: dict[str, Any] = {}
    chat_data: dict[str, Any] = {}
    bot_data: dict[str, Any] = {}

    def __init__(self, bot: Bot):
        self.bot = bot

class Persistence:
    """Equivalent of PicklePersistence, other persistence classes are not worth bothering."""
    bot_data: dict[Any, Any] = {}
    user_data: dict[str, dict[Any, Any]] = {}
    chat_data: dict[str, dict[Any, Any]] = {}

class Application:
    handlers: list[BaseHandler] = []
    persistence: Persistence | None
    signing_secret: bytes | None = None
 
    def __init__(self, app_id: str, app_secret: str, app_name: str, persistence: Persistence | None = None):
        self.bot = Bot(app_id, app_secret)
        self.persistence = persistence
        self.app_name = app_name

        self.server = Flask(app_name)
        self._setup()

    def add_handler(self, handler: BaseHandler):
        handler.app_name = self.app_name  # inject app name
        self.handlers.append(handler)

    def _setup(self):
        async def handle() -> Any:
            assert self.signing_secret is not None
            def is_valid_signature(signing_secret: bytes, body: bytes, signature: str) -> bool:
                # ref: https://open.seatalk.io/docs/server-apis-event-callback
                return hashlib.sha256(body + signing_secret).hexdigest() == signature

            body: bytes = request.get_data()
            signature: str = request.headers.get("signature", "")
            # 1. validate the signature
            if not is_valid_signature(self.signing_secret, body, signature):
                return ""
            # 2. handle events
            data: dict[str, Any] = json.loads(body)

            if data['event_type'] == EVENT_VERIFICATION:
                data = {
                    "seatalk_challenge": data['event']["seatalk_challenge"] }
                return data

            update = Update.from_data(data)
            if not update:
                print("Failed to parse update from data:", data)
                return {}

            callback = None
            context = CallbackContext(self.bot)
            if self.persistence:
                context.bot_data = self.persistence.bot_data
                assert update.message is not None
                context.chat_data = self.persistence.chat_data.setdefault(update.message.chat.chat_id, {})
                context.user_data = self.persistence.user_data.setdefault(update.message.from_user.user_id, {})

            for handler in self.handlers:
                if handler.check_update(update):
                    print("Handler", handler, "matched for update", update)
                    callback = handler.callback
                    break
            else:
                print("No handler matched for update", update)

            if callback:
                def run_async_in_thread(coro: Any):
                    loop = asyncio.new_event_loop()
                    asyncio.set_event_loop(loop)
                    loop.run_until_complete(coro)
                    loop.close()
                # need to thread because flask will hog loop
                thread = threading.Thread(target=run_async_in_thread, args=(callback(update, context),))
                thread.start()

            return {} # we need to respond in time, otherwise seatalk will retry

        self.server.add_url_rule("/", "handle", handle, methods=["POST"])

    def run_webhook(self, signing_secret: bytes, listen: str = '127.0.0.1', port: int = 80):
        self.signing_secret = signing_secret
        # self.server.run(host=listen, port=port, debug=True)
        waitress.serve(self.server, host=listen, port=port)
