"""Read-only screens: device status, device list and details, temperature history."""
import logging
from datetime import datetime

import requests

import api
import keyboards
from config import LOCAL_TZ
from ui import back, edit, md, norm_text

log = logging.getLogger(__name__)


def _local_time(iso: str | None) -> str:
    if not iso:
        return "Немає даних"
    return datetime.fromisoformat(iso).astimezone(LOCAL_TZ).strftime("%H:%M:%S")


def _value(value, unit: str) -> str:
    return f"{value}{unit}" if value is not None else "N/A"


def _status_block(d: dict) -> str:
    indoor = d["type"] == "indoor"
    temperature = f"  🌡 Поточна: *{_value(d['current_temperature'], '°C')}*"
    humidity = f"  💧 Поточна: *{_value(d['current_humidity'], '%')}*"
    lines = [f"• *{md(d['name'])}*"]
    if indoor:
        lines += [f"{temperature} (Ціль: {d['target_temperature']}°C)",
                  f"{humidity} (Ціль: {d['target_humidity']}%)"]
    else:
        side = "☀️ Сонячна" if d["sunny_side"] else "🌥 Не сонячна"
        lines += [f"  Сторона: *{side}*", temperature, humidity]
        if d.get("temperature_tolerance") is not None:
            lines.append(f"  📏 Норма: {norm_text(d['target_temperature'], d['temperature_tolerance'])}")
    lines.append(f"  🕒 Оновлено: `{_local_time(d['last_seen'])}`")
    return "\n".join(lines) + "\n\n"


async def show_devices_status(query, context=None):
    """Answers the callback itself: it shows alerts instead of plain notifications."""
    try:
        devices = api.fetch_devices()
    except requests.RequestException as exc:
        log.error("Device status failed: %s", exc)
        await query.answer("❌ Помилка зв'язку з API", show_alert=True)
        return
    if not devices:
        await edit(query, "📭 Немає зареєстрованих пристроїв.", keyboards.main_menu())
        await query.answer()
        return
    text = "📋 *Поточний стан пристроїв:*\n\n"
    for kind, title, empty in (("indoor", "🏠 *Внутрішні датчики:*", "_Немає внутрішніх датчиків_"),
                               ("outdoor", "🌤 *Зовнішні датчики:*", "_Немає зовнішніх датчиків_")):
        group = [d for d in devices if d["type"] == kind]
        text += f"{title}\n" + ("".join(_status_block(d) for d in group) if group else f"{empty}\n\n")
    if await edit(query, text, keyboards.status_actions()):
        await query.answer("✅ Оновлено")
    else:
        await query.answer("ℹ️ Нових даних від датчиків ще немає", show_alert=True)


async def show_inspect_device_list(query, context=None):
    devices = api.fetch_devices()
    if not devices:
        await edit(query, "📭 Немає зареєстрованих пристроїв.", keyboards.main_menu())
        return
    await edit(query, "🔎 *Оберіть датчик для перегляду:*",
               keyboards.device_list(devices, "view_dev_", with_sections=True))


async def show_device_details(query, context, device_id: str):
    device = api.find_device(device_id)
    if device is None:
        await edit(query, "⚠️ Датчик не знайдено.", back("inspect_menu"))
        return
    average = _value(device["avg_temperature"], "°C") if device["avg_temperature"] is not None \
        else "Немає даних"
    norm = ""
    if device["type"] == "outdoor":
        norm = (f"\n• Норма температури: "
                f"*{norm_text(device['target_temperature'], device.get('temperature_tolerance'))}*")
    await edit(query,
               "🔎 *Інформація про датчик*\n\n"
               f"• Назва: *{md(device['name'])}*\n"
               f"• ID: `{device_id}`\n"
               f"• Середня температура за 24 год: *{average}*{norm}",
               keyboards.device_actions(device_id))


async def show_history_menu(query, context, device_id: str):
    await edit(query, "📈 Оберіть період історії температури:", keyboards.history_periods(device_id))


async def show_history(query, device_id: str, period: str):
    items = api.fetch_temperature_history(device_id, period)
    title = ("🕐 *Температура за останні 24 години (погодинно):*" if period == "24h"
             else "📅 *Середня температура за останній тиждень (по днях):*")
    body = "\n".join(f"• `{i['label']}` — *{_value(i['avg_temperature'], '°C')}*" for i in items[-24:]) \
        or "_Немає даних телеметрії за обраний період._"
    await edit(query, f"{title}\n\n{body}", keyboards.history_actions(device_id))


async def show_history_24h(query, context, device_id: str):
    await show_history(query, device_id, "24h")


async def show_history_7d(query, context, device_id: str):
    await show_history(query, device_id, "7d")
