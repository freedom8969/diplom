from telegram import Update
from telegram.ext import ContextTypes

from keyboards import reply_keyboard
from ui import show_home


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await show_home(update.message, context)
    await update.message.reply_text("Скористайтесь кнопкою внизу для швидкого доступу:",
                                    reply_markup=reply_keyboard())
