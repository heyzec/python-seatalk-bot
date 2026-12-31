import logging
import os

from seatalk import Update
from seatalk.ext import Application, CallbackContext, CommandHandler


async def hello(update: Update, context: CallbackContext) -> None:
    await update.message.reply("Hello there")


logging.basicConfig()
logging.getLogger("seatalk").setLevel(logging.DEBUG)

app = Application(
    os.environ["SEATALK_APP_ID"],
    os.environ["SEATALK_APP_SECRET"],
    os.environ["SEATALK_APP_NAME"],
)

app.add_handler(CommandHandler("hello", hello))

app.run_websocket()
