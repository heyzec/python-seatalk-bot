from typing import Any

from seatalk.core import Bot


class CallbackContext:
    bot: Bot
    user_data: dict[str, Any] = {}
    chat_data: dict[str, Any] = {}
    bot_data: dict[str, Any] = {}

    def __init__(self, bot: Bot):
        self.bot = bot
