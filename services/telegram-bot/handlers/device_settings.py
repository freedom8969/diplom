"""Changing a device: name, deletion, climate targets of indoor sensors and the
temperature norm of outdoor sensors."""
import requests

import api
import keyboards
from config import (DEFAULT_TOLERANCE, HUM_MAX, HUM_MIN, NORM_MAX, NORM_MIN, TEMP_MAX, TEMP_MIN,
                    TOLERANCE_MAX, TOLERANCE_MIN)
from ui import api_error, back, expect_text, md, norm_text, parse_number, reset, show

TARGETS = {
    # step: (API setting, label, unit, min, max)
    "temp": ("temperature", "🌡 Цільова температура", "°C", TEMP_MIN, TEMP_MAX),
    "hum": ("humidity", "💧 Цільова вологість", "%", HUM_MIN, HUM_MAX),
}


# --------------------------------------------------------------------------- name, deletion
async def ask_new_name(query, context, device_id: str):
    expect_text(context, "rename_device", device_id)
    await show(query, "✏️ Введіть *нову назву* для датчика:", back(f"view_dev_{device_id}", "« Скасувати"))


async def on_new_name(message, context, text: str, device_id: str):
    reset(context)
    try:
        api.rename_device(device_id, text)
        answer = f"✅ Назву датчика оновлено на *{md(text)}*."
    except requests.RequestException as exc:
        answer = api_error(exc)
    await show(message, answer, keyboards.device_actions(device_id))


async def delete(query, context, device_id: str):
    try:
        api.delete_device(device_id)
    except requests.RequestException as exc:
        await query.answer(api_error(exc), show_alert=True)
        return
    await show(query, "🗑 Датчик видалено.", keyboards.after_delete())


# --------------------------------------------------------------------------- climate menu
async def show_climate_devices(query, context):
    devices = api.fetch_devices()
    if not devices:
        await show(query, "📭 Немає зареєстрованих пристроїв.", back("back_home"))
        return
    await show(query,
               "⚙️ *Клімат і норми*\n\n🏠 Внутрішні: цільова температура та вологість.\n"
               "🌤 Зовнішні: норма температури, поза нею приходить сповіщення.\n\nОберіть датчик:",
               keyboards.device_list(devices, "cfg_", with_sections=True))


async def show_climate_menu(target, context, device_id: str):
    reset(context)
    device = api.find_device(device_id)
    if device is None:
        await show(target, "⚠️ Датчик не знайдено.", back("select_device_menu"))
        return
    title = f"⚙️ *{md(device['name'])}*\n\n"
    if device["type"] == "indoor":
        await show(target,
                   title + f"🌡 Цільова температура: *{device['target_temperature']:g}°C*\n"
                           f"💧 Цільова вологість: *{device['target_humidity']:g}%*",
                   keyboards.climate_actions(device_id))
        return
    tolerance = device.get("temperature_tolerance")
    hint = ("Якщо температура вийде за ці межі, прийде сповіщення в Telegram."
            if tolerance is not None else "Задайте норму, щоб отримувати сповіщення, коли "
                                          "температура виходить за її межі.")
    await show(target,
               title + f"🌡 Норма температури: *{norm_text(device['target_temperature'], tolerance)}*\n\n{hint}",
               keyboards.outdoor_climate_actions(device_id, has_norm=tolerance is not None))


# --------------------------------------------------------------------------- indoor targets
async def _ask_target(query, context, device_id: str, step: str):
    _, label, unit, low, high = TARGETS[step]
    expect_text(context, step, device_id)
    await show(query, f"{label}: введіть нове значення ({low:g}–{high:g} {unit}) у чат:",
               back(f"cfg_{device_id}", "« Скасувати"))


async def ask_temperature(query, context, device_id: str):
    await _ask_target(query, context, device_id, "temp")


async def ask_humidity(query, context, device_id: str):
    await _ask_target(query, context, device_id, "hum")


async def on_target_value(message, context, text: str, device_id: str, step: str):
    setting, label, unit, low, high = TARGETS[step]
    value = parse_number(text)
    if value is None:
        await message.reply_text("⚠️ Введіть числове значення (наприклад, `22.5`).", parse_mode="Markdown")
        return
    if not low <= value <= high:
        await message.reply_text(f"⚠️ Значення має бути від {low:g} до {high:g} {unit}. Спробуйте ще раз:")
        return
    reset(context)
    try:
        api.set_target(device_id, setting, value)
        answer = f"✅ {label}: *{value:g}{unit}*"
    except requests.RequestException as exc:
        answer = api_error(exc)
    await show(message, answer, keyboards.climate_actions(device_id))


async def on_temperature(message, context, text: str, device_id: str):
    await on_target_value(message, context, text, device_id, "temp")


async def on_humidity(message, context, text: str, device_id: str):
    await on_target_value(message, context, text, device_id, "hum")


# --------------------------------------------------------------------------- outdoor norm
# Two questions: the norm temperature, then the allowed deviation. The add
# device wizard asks the same (steps "add_norm_target", "add_norm_tolerance").

NORM_TARGET_QUESTION = (f"🌡 Введіть *бажану температуру* надворі, °C "
                        f"(від {NORM_MIN:g} до {NORM_MAX:g}, наприклад `20`):")


def tolerance_question(target: float) -> str:
    return (f"Норма: *{target:g}°C*. Тепер введіть *допустиме відхилення*, °C "
            f"(від {TOLERANCE_MIN:g} до {TOLERANCE_MAX:g}). Наприклад, `5` означає "
            f"{target - 5:g}…{target + 5:g}°C. Або оберіть типове:")


async def read_norm_target(message, text: str) -> float | None:
    """The entered norm temperature, or None (the user was asked again)."""
    value = parse_number(text)
    if value is None or not NORM_MIN <= value <= NORM_MAX:
        await message.reply_text(f"⚠️ Введіть число від {NORM_MIN:g} до {NORM_MAX:g}, наприклад `20`:",
                                 parse_mode="Markdown")
        return None
    return value


async def read_tolerance(message, text: str) -> float | None:
    value = parse_number(text)
    if value is None or not TOLERANCE_MIN <= value <= TOLERANCE_MAX:
        await message.reply_text(f"⚠️ Введіть число від {TOLERANCE_MIN:g} до {TOLERANCE_MAX:g}, наприклад `5`:",
                                 parse_mode="Markdown")
        return None
    return value


async def ask_norm(query, context, device_id: str):
    expect_text(context, "norm_target", device_id)
    await show(query, NORM_TARGET_QUESTION, back(f"cfg_{device_id}", "« Скасувати"))


async def on_norm_target(message, context, text: str, device_id: str):
    target = await read_norm_target(message, text)
    if target is None:
        return
    context.user_data["norm_target"] = target
    expect_text(context, "norm_tolerance", device_id)
    await show(message, tolerance_question(target),
               keyboards.default_tolerance(f"norm_def_{device_id}", DEFAULT_TOLERANCE, f"cfg_{device_id}"))


async def on_norm_tolerance(message, context, text: str, device_id: str):
    tolerance = await read_tolerance(message, text)
    if tolerance is not None:
        await _save_norm(message, context, device_id, tolerance)


async def use_default_tolerance(query, context, device_id: str):
    await _save_norm(query, context, device_id, DEFAULT_TOLERANCE)


async def _save_norm(target, context, device_id: str, tolerance: float):
    norm = context.user_data.get("norm_target")
    if norm is None:  # e.g. the bot restarted in the middle of the dialog
        await show_climate_menu(target, context, device_id)
        return
    reset(context)
    try:
        api.set_temperature_norm(device_id, norm, tolerance)
        answer = f"✅ Норму температури встановлено: *{norm_text(norm, tolerance)}*"
    except requests.RequestException as exc:
        answer = api_error(exc)
    await show(target, answer, keyboards.outdoor_climate_actions(device_id))


async def clear_norm(query, context, device_id: str):
    api.clear_temperature_norm(device_id)
    await show(query, "🔕 Норму вимкнено: сповіщень про температуру для цього датчика не буде.",
               keyboards.outdoor_climate_actions(device_id, has_norm=False))
