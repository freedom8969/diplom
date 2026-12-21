"""Telegram bot: device registration and climate control.

Structure:
    api.py          client of the ingestion-service device API
    keyboards.py    all keyboards
    ui.py           Markdown escaping, message editing, dialog state
    views.py        read-only screens (status, device details, history)
    handlers/       commands, button and text routing, add-device wizard,
                    device settings
"""
import logging

from telegram import Update
from telegram.ext import (ApplicationBuilder, ApplicationHandlerStop, CallbackQueryHandler,
                          CommandHandler, ContextTypes, MessageHandler, TypeHandler, filters)

from config import ALLOWED_USER_IDS, TELEGRAM_TOKEN
from handlers import button_handler, start, text_message_handler

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
# httpx logs every request URL, and Telegram URLs contain the bot token
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("telegram-bot")


async def access_guard(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Runs before every handler and stops updates from users not in ALLOWED_USER_IDS."""
    if not ALLOWED_USER_IDS:
        return
    user = update.effective_user
    if user is not None and user.id in ALLOWED_USER_IDS:
        return
    log.warning("Access denied for user id=%s", user.id if user else None)
    if update.callback_query:
        await update.callback_query.answer("⛔ Немає доступу", show_alert=True)
    elif update.effective_message:
        await update.effective_message.reply_text(
            f"⛔ Немає доступу. Ваш Telegram ID: {user.id if user else '?'}")
    raise ApplicationHandlerStop


def main():
    if not TELEGRAM_TOKEN:
        raise SystemExit("TELEGRAM_BOT_TOKEN is not set (see .env.example)")
    if not ALLOWED_USER_IDS:
        log.warning("ALLOWED_USER_IDS is empty: the bot is open to everyone")

    app = ApplicationBuilder().token(TELEGRAM_TOKEN).build()
    app.add_handler(TypeHandler(Update, access_guard), group=-1)
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_message_handler))
    log.info("Bot is running")
    app.run_polling()


if __name__ == "__main__":
    main()
