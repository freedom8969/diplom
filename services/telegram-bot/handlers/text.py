"""Text messages: the persistent "panel" button and answers to the step the
bot is waiting for (see ui.expect_text)."""
from telegram import Update
from telegram.ext import ContextTypes

from handlers import add_device, device_settings
from keyboards import PANEL_BUTTON
from ui import show_home

STEPS = {
    "add_device_id": add_device.on_device_id,
    "add_room": add_device.on_room,
    "add_outdoor_name": add_device.on_outdoor_name,
    "add_norm_target": add_device.on_norm_target,
    "add_norm_tolerance": add_device.on_norm_tolerance,
    "rename_device": device_settings.on_new_name,
    "temp": device_settings.on_temperature,
    "hum": device_settings.on_humidity,
    "norm_target": device_settings.on_norm_target,
    "norm_tolerance": device_settings.on_norm_tolerance,
}


async def text_message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    if text == PANEL_BUTTON:
        await show_home(update.message, context)
        return
    waiting = context.user_data.get("waiting_for")
    if not waiting or not text:
        return
    step, device_id = waiting
    await STEPS[step](update.message, context, text, device_id)
