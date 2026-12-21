"""All keyboards of the bot. callback_data values are routed in handlers/callbacks.py."""
from telegram import InlineKeyboardButton as Button
from telegram import InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup

PANEL_BUTTON = "🎛 Панель керування"
CANCEL = Button("« Скасувати", callback_data="back_home")


def reply_keyboard() -> ReplyKeyboardMarkup:
    """Persistent button under the input field."""
    return ReplyKeyboardMarkup([[KeyboardButton(PANEL_BUTTON)]], resize_keyboard=True, is_persistent=True)


def main_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [Button("📋 Статус пристроїв", callback_data="list_devices")],
        [Button("🔎 Перегляд датчика", callback_data="inspect_menu")],
        [Button("➕ Додати датчик", callback_data="add_device_start")],
        [Button("⚙️ Клімат і норми", callback_data="select_device_menu")],
    ])


def cancel() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[CANCEL]])


def device_type_choice() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [Button("🏠 Внутрішній (indoor)", callback_data="addtype_indoor"),
         Button("🌤 Зовнішній (outdoor)", callback_data="addtype_outdoor")],
        [CANCEL],
    ])


def side_choice() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [Button("☀️ Сонячна сторона", callback_data="sunny_yes"),
         Button("🌥 Не сонячна сторона", callback_data="sunny_no")],
        [CANCEL],
    ])


def outdoor_name_choice() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [Button("✏️ Ввести назву", callback_data="outdoor_name_custom")],
        [Button("⏭ Пропустити назву", callback_data="outdoor_name_skip")],
        [CANCEL],
    ])


def outdoor_norm_choice() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [Button("🌡 Задати норму температури", callback_data="add_norm_set")],
        [Button("⏭ Без норми", callback_data="add_norm_skip")],
        [CANCEL],
    ])


def default_tolerance(callback: str, tolerance: float, cancel: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [Button(f"± {tolerance:g}°C (типово)", callback_data=callback)],
        [Button("« Скасувати", callback_data=cancel)],
    ])


def status_actions() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[Button("🔄 Оновити", callback_data="refresh_devices"),
                                  Button("« Назад", callback_data="back_home")]])


def device_list(devices: list[dict], callback_prefix: str, with_sections: bool) -> InlineKeyboardMarkup:
    """One button per device; optionally grouped into indoor / outdoor sections."""
    rows = []
    for kind, icon, title in (("indoor", "🏠", "Внутрішні"), ("outdoor", "🌤", "Зовнішні")):
        group = [d for d in devices if d["type"] == kind]
        if group and with_sections:
            rows.append([Button(f"── {icon} {title} ──", callback_data="noop")])
        rows += [[Button(f"{icon} {d['name']}", callback_data=f"{callback_prefix}{d['device_id']}")]
                 for d in group]
    rows.append([Button("« Назад", callback_data="back_home")])
    return InlineKeyboardMarkup(rows)


def device_actions(device_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [Button("✏️ Редагувати назву", callback_data=f"edit_name_{device_id}")],
        [Button("📈 Історія телеметрії", callback_data=f"hist_menu_{device_id}")],
        [Button("🗑 Видалити", callback_data=f"del_dev_{device_id}")],
        [Button("« До списку датчиків", callback_data="inspect_menu")],
    ])


def history_periods(device_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [Button("🕐 За останні 24 год (погодинно)", callback_data=f"hist_24h_{device_id}")],
        [Button("📅 За останній тиждень (по днях)", callback_data=f"hist_7d_{device_id}")],
        [Button("« Назад до датчика", callback_data=f"view_dev_{device_id}")],
    ])


def history_actions(device_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [Button("« Інший період", callback_data=f"hist_menu_{device_id}")],
        [Button("« До датчика", callback_data=f"view_dev_{device_id}")],
    ])


def after_delete() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [Button("« До списку датчиків", callback_data="inspect_menu")],
        [Button("🏠 Головне меню", callback_data="back_home")],
    ])


def climate_actions(device_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [Button("🌡 Змінити температуру", callback_data=f"set_t_{device_id}")],
        [Button("💧 Змінити вологість", callback_data=f"set_h_{device_id}")],
        [Button("« До списку пристроїв", callback_data="select_device_menu")],
    ])


def outdoor_climate_actions(device_id: str, has_norm: bool = True) -> InlineKeyboardMarkup:
    rows = [[Button("🌡 Задати норму температури" if not has_norm else "🌡 Змінити норму",
                    callback_data=f"set_n_{device_id}")]]
    if has_norm:
        rows.append([Button("🔕 Вимкнути норму", callback_data=f"clr_n_{device_id}")])
    rows.append([Button("« До списку пристроїв", callback_data="select_device_menu")])
    return InlineKeyboardMarkup(rows)
