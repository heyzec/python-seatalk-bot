import logging
import os

from seatalk import Update
from seatalk.ext import Application, CallbackContext, CommandHandler


async def hello(update: Update, context: CallbackContext) -> None:
    chat_id = update.message.chat.id
    await context.bot.send_message(chat_id, f"Hello there")


logging.basicConfig()
logging.getLogger("seatalk").setLevel(logging.DEBUG)

app = Application(
    os.environ["SEATALK_APP_ID"],
    os.environ["SEATALK_APP_SECRET"],
    os.environ["SEATALK_APP_NAME"],
)

app.add_handler(CommandHandler("hello", hello))

app.run_webhook(
    os.environ["SEATALK_SIGNING_SECRET"].encode(), listen="0.0.0.0", port=8080
)
