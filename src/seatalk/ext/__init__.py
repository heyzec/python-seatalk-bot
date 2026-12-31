from __future__ import annotations
import abc
import asyncio
from collections.abc import Coroutine
import logging
import re
from typing import Any, Callable, override

from seatalk.ext.updater import Updater, WebhookUpdater, WebsocketUpdater

from ..core import Bot, Update
from .context import CallbackContext
from .jobs import JobQueue

logger = logging.getLogger(__name__)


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
        self.pattern = re.compile(pattern) if pattern else None

    @override
    def check_update(self, update: Update) -> Update | None:
        if update.callback_query is None:
            return None
        if self.pattern and not self.pattern.search(update.callback_query.data):
            return None
        return update


class Persistence:
    """Equivalent of PicklePersistence, other persistence classes are not worth bothering."""

    bot_data: dict[Any, Any] = {}
    user_data: dict[str, dict[Any, Any]] = {}
    chat_data: dict[str, dict[Any, Any]] = {}


class Application:
    handlers: dict[int, list[BaseHandler]] = {}

    def __init__(
        self,
        app_id: str,
        app_secret: str,
        app_name: str,
        persistence: Persistence | None = None,
        post_init: Callable[[Application], Coroutine[Any, Any, None]] | None = None,
        post_shutdown: Callable[[Application], Coroutine[Any, Any, None]] | None = None,
    ):
        self.app_id: str = app_id
        self.app_secret: str = app_secret
        self.bot: Bot = Bot(app_id, app_secret)
        self.persistence: Persistence | None = persistence
        self.app_name: str = app_name
        self.post_init = post_init
        self.post_shutdown = post_shutdown

        self.job_queue: JobQueue = JobQueue(self.bot)

        self.token: str | None = None

    def add_handler(self, handler: BaseHandler, group: int = 0):
        handler.app_name = self.app_name  # inject app name
        self.handlers.setdefault(group, []).append(handler)

    def remove_handler(self, handler: BaseHandler, group: int = 0):
        handler.app_name = self.app_name  # inject app name
        self.handlers[group].remove(handler)

    def handle_update(self, update: Update):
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
                    logger.debug("Handler %s matched for update %s", handler, update)
                    callback = handler.callback
                    break
            else:
                logger.debug("No handler matched for update %s", update)

            if callback:
                # create task instead of awaiting, we need to respond in time, otherwise seatalk will retry
                _ = asyncio.create_task(callback(update, context))

    async def run(self, updater: Updater):
        await updater.setup()
        if self.post_init is not None:
            await self.post_init(self)
        _ = self.job_queue.start()
        try:
            async for update in updater.get_updates():
                self.handle_update(update)
        finally:
            if self.post_shutdown is not None:
                await self.post_shutdown(self)

    def run_webhook(
        self, signing_secret: bytes, listen: str = "127.0.0.1", port: int = 80
    ):
        updater = WebhookUpdater(signing_secret, self.bot, listen, port)
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(self.run(updater))

    def run_websocket(self):
        updater = WebsocketUpdater(
            app_id=self.app_id, app_secret=self.app_secret, bot=self.bot
        )
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(self.run(updater))
