from __future__ import annotations

from typing import Any, Callable, override

import asyncio
from collections.abc import Coroutine
import abc
import hashlib
import json
import re

import aiohttp
import aiohttp.web

from .context import CallbackContext
from .jobs import JobQueue
from ..core import (
    Bot,
    Update,
    EVENT_VERIFICATION,
)

# Re-export symbols
__all__ = ["CallbackContext"]


class BaseFilter(abc.ABC):
    def __and__(self, other: BaseFilter) -> BaseFilter:
        raise NotImplementedError("Filter combination not implemented yet")

    def __or__(self, other: BaseFilter) -> BaseFilter:
        raise NotImplementedError("Filter combination not implemented yet")

    @abc.abstractmethod
    def filter(self, event: Update) -> bool: ...


class Regex(BaseFilter):
    def __init__(self, pattern: str):
        self.pattern = re.compile(pattern)

    @override
    def filter(self, event: Update) -> bool:
        if event.message is None or event.message.text is None:
            return False
        return bool(self.pattern.search(event.message.text))


Callback = Callable[["Update", "CallbackContext"], Coroutine[None, None, None]]


class BaseHandler(abc.ABC):
    app_name: str
    callback: Callback

    @abc.abstractmethod
    def check_update(self, update: Update) -> None | Update: ...


class MessageHandler(BaseHandler):
    def __init__(self, filter: BaseFilter, callback: Callback):  # no filters for now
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


class CallbackQueryHandler(BaseHandler):
    def __init__(self, callback: Callback, pattern: str | None = None):
        self.callback = callback
        self.pattern = pattern

    @override
    def check_update(self, update: Update) -> Update | None:
        if update.callback_query is None:
            return None
        if self.pattern and self.pattern != update.callback_query.data:
            return None
        return update


class Persistence:
    """Equivalent of PicklePersistence, other persistence classes are not worth bothering."""

    bot_data: dict[Any, Any] = {}
    user_data: dict[str, dict[Any, Any]] = {}
    chat_data: dict[str, dict[Any, Any]] = {}


class Application:
    handlers: dict[int, list[BaseHandler]] = {}
    persistence: Persistence | None
    signing_secret: bytes | None = None

    def __init__(
        self,
        app_id: str,
        app_secret: str,
        app_name: str,
        persistence: Persistence | None = None,
    ):
        self.bot: Bot = Bot(app_id, app_secret)
        self.persistence: Persistence | None = persistence
        self.app_name: str = app_name

        self.job_queue: JobQueue = JobQueue(self.bot)

        self.server: aiohttp.web.Application = aiohttp.web.Application()
        self._setup()

    def add_handler(self, handler: BaseHandler, group: int = 0):
        handler.app_name = self.app_name  # inject app name
        self.handlers.setdefault(group, []).append(handler)

    def remove_handler(self, handler: BaseHandler, group: int = 0):
        handler.app_name = self.app_name  # inject app name
        self.handlers[group].remove(handler)

    def _setup(self):
        async def handle(request: aiohttp.web.Request) -> aiohttp.web.Response:
            assert self.signing_secret is not None

            def is_valid_signature(
                signing_secret: bytes, body: bytes, signature: str
            ) -> bool:
                # ref: https://open.seatalk.io/docs/server-apis-event-callback
                return hashlib.sha256(body + signing_secret).hexdigest() == signature

            body: bytes = await request.read()
            signature: str = request.headers.get("signature", "")
            # 1. validate the signature
            if not is_valid_signature(self.signing_secret, body, signature):
                return aiohttp.web.Response()
            # 2. handle events
            data: dict[str, Any] = json.loads(body)

            if data["event_type"] == EVENT_VERIFICATION:
                data = {"seatalk_challenge": data["event"]["seatalk_challenge"]}
                return aiohttp.web.json_response(data)

            update = Update.from_data(data)
            if not update:
                print("Failed to parse update from data:", data)
                return aiohttp.web.Response()

            callback = None
            context = CallbackContext(self.bot)
            if self.persistence:
                context.bot_data = self.persistence.bot_data
                assert update.effective_chat is not None
                assert update.effective_user is not None
                context.chat_data = self.persistence.chat_data.setdefault(
                    update.effective_chat.chat_id, {}
                )
                context.user_data = self.persistence.user_data.setdefault(
                    update.effective_user.user_id, {}
                )

            for group, handlers in sorted(self.handlers.items()):
                for handler in handlers:
                    if handler.check_update(update):
                        print("Handler", handler, "matched for update", update)
                        callback = handler.callback
                        break
                else:
                    print("No handler matched for update", update)

                if callback:
                    # create task instead of awaiting, we need to respond in time, otherwise seatalk will retry
                    _ = asyncio.create_task(callback(update, context))

            return aiohttp.web.Response()

        _ = self.server.add_routes([aiohttp.web.post("/", handle)])

    def run_webhook(
        self, signing_secret: bytes, listen: str = "127.0.0.1", port: int = 80
    ):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.create_task(self.job_queue.start())

        self.signing_secret = signing_secret
        aiohttp.web.run_app(self.server, host=listen, port=port, loop=loop)
