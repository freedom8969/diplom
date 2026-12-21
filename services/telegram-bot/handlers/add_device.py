"""Wizard "➕ Додати датчик", step by step:

    1. device_id (text)          -> 2. type (button)
    indoor:  3. room (text)      -> device is created, name = room
    outdoor: 3. side (button)    -> 4. own name (text) or skip
             -> 5. temperature norm: temperature + allowed deviation, or skip
             -> device is created
"""
import requests

import api
import keyboards
from config import DEFAULT_TOLERANCE, DEVICE_ID_RE, INDOOR_DEFAULT_HUM, INDOOR_DEFAULT_TEMP
from handlers.device_settings import (NORM_TARGET_QUESTION, read_norm_target, read_tolerance,
                                      tolerance_question)
from ui import api_error, expect_text, md, norm_text, reset, show

LOST = "⚠️ Втрачено `device_id`. Почніть додавання спочатку."


def _pending(context) -> dict | None:
    pending = context.user_data.get("pending_device")
    return pending if pending and pending.get("device_id") else None


async def _restart(target, context):
    reset(context)
    await show(target, LOST, keyboards.main_menu())


# --------------------------------------------------------------------------- 1. device_id
async def start(query, context):
    reset(context)
    expect_text(context, "add_device_id")
    await show(query,
               "➕ *Підключення та додавання датчика*\n\n"
               "Крок 1: Введіть `device_id` датчика, який уже запущений у мережі "
               "(наприклад, `device-outdoor-02`).\n\n"
               "💡 Віртуальний датчик без Wokwi: почніть ID з `sim-` (наприклад, `sim-kitchen`) — "
               "його автоматично запустить device-simulator у кластері.",
               keyboards.cancel())


async def on_device_id(message, context, text: str, _device_id=None):
    if not DEVICE_ID_RE.match(text):
        await message.reply_text(
            "⚠️ `device_id` має бути без пробілів і містити лише латинські літери, цифри, "
            "`-` або `_` (наприклад, `device-outdoor-02`). Спробуйте ще раз:",
            parse_mode="Markdown")
        return
    reset(context)
    context.user_data["pending_device"] = {"device_id": text}
    await show(message, f"ID `{text}` збережено.\n\nКрок 2: Оберіть *тип датчика*:",
               keyboards.device_type_choice())


# --------------------------------------------------------------------------- 2. type
async def choose_indoor(query, context):
    pending = _pending(context)
    if pending is None:
        return await _restart(query, context)
    pending["type"] = "indoor"
    expect_text(context, "add_room")
    await show(query,
               f"ID: `{pending['device_id']}`\nТип: *🏠 Внутрішній (indoor)*\n\n"
               "Крок 3: Введіть *назву кімнати* (наприклад, `Спальня` або `Вітальня`):",
               keyboards.cancel())


async def choose_outdoor(query, context):
    pending = _pending(context)
    if pending is None:
        return await _restart(query, context)
    pending["type"] = "outdoor"
    await show(query,
               f"ID: `{pending['device_id']}`\nТип: *🌤 Зовнішній (outdoor)*\n\n"
               "Крок 3: Це *сонячна чи не сонячна сторона*?",
               keyboards.side_choice())


# --------------------------------------------------------------------------- 3. indoor: room
async def on_room(message, context, text: str, _device_id=None):
    pending = _pending(context)
    if pending is None:
        return await _restart(message, context)
    await _create(message, context, {
        "device_id": pending["device_id"], "type": "indoor", "name": text, "room": text,
        "target_temperature": INDOOR_DEFAULT_TEMP, "target_humidity": INDOOR_DEFAULT_HUM,
    })


# --------------------------------------------------------------------------- 3-4. outdoor: side, name
async def choose_side(query, context, sunny: bool):
    pending = _pending(context)
    if pending is None:
        return await _restart(query, context)
    pending["sunny_side"] = sunny
    await show(query,
               f"ID: `{pending['device_id']}`\nСторона: *{_side(sunny)}*\n\n"
               "Бажаєте задати власну назву датчика чи пропустити?",
               keyboards.outdoor_name_choice())


async def choose_sunny(query, context):
    await choose_side(query, context, True)


async def choose_shady(query, context):
    await choose_side(query, context, False)


async def ask_outdoor_name(query, context):
    if _pending(context) is None:
        return await _restart(query, context)
    expect_text(context, "add_outdoor_name")
    await show(query, "✏️ Введіть *назву зовнішнього датчика* (наприклад, `Балкон` або `Фасад`):",
               keyboards.cancel())


async def on_outdoor_name(message, context, text: str, _device_id=None):
    await _offer_norm(message, context, name=text)


async def skip_outdoor_name(query, context):
    await _offer_norm(query, context, name=None)


# --------------------------------------------------------------------------- 5. outdoor: norm
async def _offer_norm(target, context, name):
    pending = _pending(context)
    if pending is None:
        return await _restart(target, context)
    sunny = pending.get("sunny_side", False)
    pending["name"] = name or ("Зовнішній (сонячна сторона)" if sunny else "Зовнішній (не сонячна сторона)")
    context.user_data.pop("waiting_for", None)
    await show(target,
               f"Назва: *{md(pending['name'])}*\n\n"
               "Задати *норму температури*? Ви вкажете бажану температуру й допустиме "
               "відхилення (наприклад, 20 ± 5°C), і коли температура вийде за ці межі, "
               "прийде сповіщення. Норму можна змінити пізніше в «⚙️ Клімат і норми».",
               keyboards.outdoor_norm_choice())


async def ask_norm(query, context):
    if _pending(context) is None:
        return await _restart(query, context)
    expect_text(context, "add_norm_target")
    await show(query, NORM_TARGET_QUESTION, keyboards.cancel())


async def on_norm_target(message, context, text: str, _device_id=None):
    pending = _pending(context)
    if pending is None:
        return await _restart(message, context)
    target = await read_norm_target(message, text)
    if target is None:
        return
    pending["target_temperature"] = target
    expect_text(context, "add_norm_tolerance")
    await show(message, tolerance_question(target),
               keyboards.default_tolerance("add_norm_default", DEFAULT_TOLERANCE, "back_home"))


async def on_norm_tolerance(message, context, text: str, _device_id=None):
    tolerance = await read_tolerance(message, text)
    if tolerance is not None:
        await _create_outdoor(message, context, tolerance)


async def use_default_tolerance(query, context):
    await _create_outdoor(query, context, DEFAULT_TOLERANCE)


async def skip_norm(query, context):
    await _create_outdoor(query, context, None)


async def _create_outdoor(target, context, tolerance):
    pending = _pending(context)
    if pending is None or (tolerance is not None and "target_temperature" not in pending):
        return await _restart(target, context)
    payload = {"device_id": pending["device_id"], "type": "outdoor",
               "sunny_side": pending.get("sunny_side", False), "name": pending["name"]}
    if tolerance is not None:
        payload |= {"target_temperature": pending["target_temperature"],
                    "temperature_tolerance": tolerance}
    await _create(target, context, payload)


# --------------------------------------------------------------------------- result
def _side(sunny: bool) -> str:
    return "☀️ Сонячна сторона" if sunny else "🌥 Не сонячна сторона"


async def _create(target, context, payload: dict):
    reset(context)
    try:
        api.create_device(payload)
    except requests.RequestException as exc:
        await show(target, api_error(exc), keyboards.main_menu())
        return
    if payload["type"] == "indoor":
        detail = f"• Кімната: *{md(payload['room'])}*"
    else:
        norm = norm_text(payload.get("target_temperature", 0), payload.get("temperature_tolerance"))
        detail = f"• Сторона: *{_side(payload['sunny_side'])}*\n• Норма температури: *{norm}*"
    await show(target,
               "✅ Датчик підключено та додано!\n\n"
               f"• Назва: *{md(payload['name'])}*\n"
               f"• ID: `{payload['device_id']}`\n"
               f"• Тип: `{payload['type']}`\n{detail}",
               keyboards.main_menu())
