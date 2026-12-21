"""Routing of inline buttons (callback_data) to handlers.

Handlers take (query, context) for fixed buttons and (query, context,
device_id) for buttons that carry a device id after a prefix.
"""
import logging

import requests
from telegram import Update
from telegram.ext import ContextTypes

import views
from handlers import add_device, device_settings
from ui import show_home

log = logging.getLogger(__name__)


async def _home(query, context):
    await show_home(query, context)


async def _noop(query, context):
    pass


BUTTONS = {
    "back_home": _home,
    "noop": _noop,
    "list_devices": views.show_devices_status,
    "refresh_devices": views.show_devices_status,
    "inspect_menu": views.show_inspect_device_list,
    "select_device_menu": device_settings.show_climate_devices,
    "add_device_start": add_device.start,
    "addtype_indoor": add_device.choose_indoor,
    "addtype_outdoor": add_device.choose_outdoor,
    "sunny_yes": add_device.choose_sunny,
    "sunny_no": add_device.choose_shady,
    "outdoor_name_custom": add_device.ask_outdoor_name,
    "outdoor_name_skip": add_device.skip_outdoor_name,
    "add_norm_set": add_device.ask_norm,
    "add_norm_skip": add_device.skip_norm,
    "add_norm_default": add_device.use_default_tolerance,
}

DEVICE_BUTTONS = {  # prefix + device_id
    "view_dev_": views.show_device_details,
    "hist_menu_": views.show_history_menu,
    "hist_24h_": views.show_history_24h,
    "hist_7d_": views.show_history_7d,
    "edit_name_": device_settings.ask_new_name,
    "del_dev_": device_settings.delete,
    "cfg_": device_settings.show_climate_menu,
    "set_t_": device_settings.ask_temperature,
    "set_h_": device_settings.ask_humidity,
    "set_n_": device_settings.ask_norm,
    "norm_def_": device_settings.use_default_tolerance,
    "clr_n_": device_settings.clear_norm,
}

# These answer the callback themselves (with an alert); a callback can be answered once.
SELF_ANSWERING = {views.show_devices_status}


def _route(data: str):
    if data in BUTTONS:
        return BUTTONS[data], ()
    for prefix, handler in DEVICE_BUTTONS.items():
        if data.startswith(prefix):
            return handler, (data[len(prefix):],)
    return None, ()


async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    handler, args = _route(query.data)
    if handler is None:
        log.warning("Unknown button %r", query.data)
        await query.answer()
        return
    if handler not in SELF_ANSWERING:
        await query.answer()
    try:
        await handler(query, context, *args)
    except requests.RequestException as exc:
        log.error("API call for button %r failed: %s", query.data, exc)
        await query.message.reply_text("❌ Помилка зв'язку з API, спробуйте ще раз.")
