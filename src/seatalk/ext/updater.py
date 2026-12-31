# pyright: reportAny=false
from __future__ import annotations
import abc
import asyncio
from dataclasses import MISSING, dataclass, field, fields, is_dataclass
import hashlib
import json
import logging
from typing import Any, AsyncGenerator, Self, get_type_hints
import uuid

import aiohttp
import aiohttp.web
import websockets
from websockets.asyncio.client import ClientConnection

from seatalk.core import EVENT_VERIFICATION, Bot, Update

logger = logging.getLogger(__name__)


class Updater:
    @abc.abstractmethod
    async def setup(self): ...

    @abc.abstractmethod
    async def get_updates(self) -> AsyncGenerator[Update, None]:
        raise NotImplementedError("get_updates must be implemented by subclasses")
        yield  # pyright: ignore


class WebhookUpdater(Updater):
    def __init__(
        self,
        signing_secret: bytes,
        bot: Bot,
        listen: str = "127.0.0.1",
        port: int = 80,
    ):
        self.signing_secret = signing_secret
        self.bot = bot
        self.listen = listen
        self.port = port

        self.queue: asyncio.Queue[Update] = asyncio.Queue()

    async def setup(self):
        server = aiohttp.web.Application()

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

            update = await Update.from_data(data, self.bot)
            if not update:
                logger.warning("Failed to parse update from data: %s", data)
                return aiohttp.web.Response()

            self.queue.put_nowait(update)

            return aiohttp.web.Response()

        server.add_routes([aiohttp.web.post("/", handle)])

        # aiohttp.web.run_app(server, host=listen, port=port, loop=loop)
        runner = aiohttp.web.AppRunner(server)
        await runner.setup()
        site = aiohttp.web.TCPSite(
            runner,
            host=self.listen,
            port=self.port,
        )
        await site.start()

    async def get_updates(self) -> AsyncGenerator[Update, None]:
        while True:
            update = await self.queue.get()
            yield update


CODE_OK = 0
COMMAND_REGISTER = "register"
DEFAULT_WEB_SOCKET_URL = "wss://ws-openapi.haiserve.com/ws/bot"


class Serializable:
    @classmethod
    def from_dict(cls, data: Any) -> Self:
        assert is_dataclass(cls), f"{cls.__name__} must be a dataclass"

        data = data if isinstance(data, dict) else {}
        hints = get_type_hints(cls)

        kwargs: dict[str, Any] = {}
        for field in fields(cls):
            value = data.get(field.name)

            # resolved version of what field.type is trying to represent
            annotation = hints[field.name]

            if isinstance(value, dict) and issubclass(annotation, Serializable):
                value = annotation.from_dict(value)
            elif value is None:
                assert field.default is not MISSING
                value = field.default

            if annotation is not Any:
                assert isinstance(value, annotation)
            kwargs[field.name] = value

        return cls(**kwargs)

    def to_dict(self) -> dict[str, Any]:
        if not is_dataclass(self):
            raise TypeError(f"{type(self).__name__} must be a dataclass")

        result: dict[str, Any] = {}
        for field in fields(self):
            value = getattr(self, field.name)
            if isinstance(value, Serializable):
                value = value.to_dict()
            if value:
                result[field.name] = value
        return result


@dataclass
class Header(Serializable):
    app_id: str = ""
    app_secret: str = ""
    token: str = ""
    sid: str = ""
    callback_id: str = ""
    rid: str = ""


@dataclass
class Envelope(Serializable):
    cmd: str
    header: Header = field(default_factory=Header)
    data: Any = None
    code: int = 0
    message: str = ""


class WebsocketUpdater(Updater):
    def __init__(self, app_id: str, app_secret: str, bot: Bot):
        self.app_id: str = app_id
        self.app_secret: str = app_secret
        self.bot = bot
        self._ws: ClientConnection | None = None

    @property
    def ws(self) -> ClientConnection:
        if self._ws is None:
            raise ValueError("WebSocket is not connected")
        return self._ws

    async def ws_send(self, envelope: Envelope):
        if not envelope.header.rid:
            envelope.header.rid = uuid.uuid4().hex
        payload = json.dumps(
            envelope.to_dict(), ensure_ascii=False, separators=(",", ":")
        )
        assert self.ws is not None
        await self.ws.send(payload)

    async def ws_connect(self):
        self._ws = await websockets.connect(
            DEFAULT_WEB_SOCKET_URL,
            # additional_headers=self.request_headers,
            open_timeout=15.0,
        )
        logger.info("WebSocket connected")
        await self.ws_send(
            Envelope(
                cmd=COMMAND_REGISTER,
                header=Header(app_id=self.app_id, app_secret=self.app_secret),
            )
        )

        assert self.ws is not None
        message = await self.ws.recv()
        logger.debug("Received register frame: %s", message)
        try:
            env = Envelope.from_dict(json.loads(message))
        except Exception as exc:
            raise ValueError("invalid json in register phase: %s" % exc)
        if env.cmd != COMMAND_REGISTER:
            raise ValueError(
                'expected cmd "%s" first, got "%s" (%s)'
                % (COMMAND_REGISTER, env.cmd, env.message)
            )
        if env.code != CODE_OK:
            raise ValueError(
                "register rejected: code=%d msg=%s" % (env.code, env.message)
            )
        if not env.header.token:
            raise ValueError("register ok but empty token")
        data = env.data if isinstance(env.data, dict) else {}
        self.token = env.header.token
        # self.ping_interval = (
        #     float(data.get("heartbeat_interval") or 0) or self.ping_interval
        # )
        # print(
        #     f"[ws] registered token={self._token} heartbeat_interval={self.ping_interval}"
        # )

    async def ping_loop(self):
        assert self.token is not None
        while True:
            await self.ws_send(Envelope(cmd="ping", header=Header(token=self.token)))
            # await asyncio.sleep(self.ping_interval)
            await asyncio.sleep(10)

    async def setup(self):
        await self.ws_connect()
        ping_task = asyncio.create_task(self.ping_loop())

    async def get_updates(self) -> AsyncGenerator[Update, None]:
        await self.setup()
        assert self.token is not None
        async for message in self.ws:
            logger.debug("Received frame: %s", message)
            try:
                env = Envelope.from_dict(json.loads(message))
            except Exception as exc:
                logger.warning("Invalid frame: %r, raw=%s", exc, message)
                continue
            logger.debug(
                "cmd=%s code=%s message=%r data=%s",
                env.cmd,
                env.code,
                env.message,
                env.data,
            )
            if env.cmd == "event" and env.header.callback_id:
                logger.debug("Acking callback %s", env.header.callback_id)
                await self.ws_send(
                    Envelope(
                        cmd="ack",
                        header=Header(
                            token=self.token, callback_id=env.header.callback_id
                        ),
                    )
                )
                update = await Update.from_data(env.data, self.bot)
                if not update:
                    logger.warning("Failed to parse update from data: %s", env.data)
                    continue
                logger.debug("Update: %s", update)
                yield update
