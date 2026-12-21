"""Helpers shared by all screens: Markdown, editing messages, dialog state."""
import requests
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import BadRequest
from telegram.helpers import escape_markdown

from keyboards import main_menu

HOME_TEXT = "🤖 *Головна панель керування IoT-кліматом*:"


def md(text) -> str:
    """Escape user-provided text (device names, rooms) for Markdown."""
    return escape_markdown(str(text), version=1)


def back(callback: str, label: str = "« Назад") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton(label, callback_data=callback)]])


def parse_number(text: str) -> float | None:
    """"22,5" / "22.5" / "-3" -> float; None if it is not a number."""
    try:
        return float(text.strip().replace(",", "."))
    except ValueError:
        return None


def norm_text(target: float, tolerance: float | None) -> str:
    """Outdoor temperature norm for messages: "20 ± 5°C (15…25°C)"."""
    if tolerance is None:
        return "не задана"
    return f"{target:g} ± {tolerance:g}°C ({target - tolerance:g}…{target + tolerance:g}°C)"


def api_error(exc: Exception) -> str:
    if isinstance(exc, requests.HTTPError) and exc.response is not None:
        return f"❌ Помилка сервера (код {exc.response.status_code})."
    return "❌ Немає зв'язку з API."


# --------------------------------------------------------------------------- dialog state
# context.user_data["waiting_for"] = (step, device_id): what the next text
# message means; "pending_device": device being added; "norm_target": entered
# norm temperature while the bot waits for the tolerance.

def reset(context):
    for key in ("waiting_for", "pending_device", "norm_target"):
        context.user_data.pop(key, None)


def expect_text(context, step: str, device_id: str = None):
    context.user_data["waiting_for"] = (step, device_id)


# --------------------------------------------------------------------------- output
async def edit(query, text: str, markup=None) -> bool:
    """Edit the message of a button. Returns False if nothing changed (e.g.
    "refresh" pressed without new data), which is not an error."""
    try:
        await query.edit_message_text(text, reply_markup=markup, parse_mode="Markdown")
        return True
    except BadRequest as exc:
        if "Message is not modified" not in str(exc):
            raise
        return False


async def show(target, text: str, markup=None):
    """Answer with a new message (target = Message) or edit the current one
    (target = CallbackQuery)."""
    if hasattr(target, "edit_message_text"):
        await edit(target, text, markup)
    else:
        await target.reply_text(text, reply_markup=markup, parse_mode="Markdown")


async def show_home(target, context):
    reset(context)
    await show(target, HOME_TEXT, main_menu())
