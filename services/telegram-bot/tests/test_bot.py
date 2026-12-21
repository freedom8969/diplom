"""Bot logic without Telegram and without the API (both are faked)."""
import asyncio
import inspect
from types import SimpleNamespace

import pytest

import api
import keyboards
from handlers import add_device, callbacks, device_settings, text

DEVICE = {"device_id": "kit", "name": "my_room *1*", "type": "indoor", "room": "my_room",
          "sunny_side": None, "target_temperature": 22.0, "target_humidity": 50.0,
          "current_temperature": 21.5, "current_humidity": 48.0,
          "last_seen": "2026-11-30T10:00:00+00:00", "avg_temperature": 21.7}


class Fake:
    """Stands for a CallbackQuery and a Message: records what the bot shows."""

    def __init__(self):
        self.shown, self.answers = [], []

    async def edit_message_text(self, text, reply_markup=None, parse_mode=None):
        self.shown.append(text)

    async def reply_text(self, text, reply_markup=None, parse_mode=None):
        self.shown.append(text)

    async def answer(self, text=None, show_alert=False):
        self.answers.append(text)


def update(message, text_):
    """Update with a text message from the user."""
    message.text = text_
    return SimpleNamespace(message=message)


def callback(query, data):
    """Update with a pressed button."""
    query.data = data
    return SimpleNamespace(callback_query=query)


def run(coro):
    return asyncio.run(coro)


def context():
    return SimpleNamespace(user_data={})


def all_callbacks():
    """callback_data of every button of every keyboard."""
    data = set()
    for name, build in inspect.getmembers(keyboards, inspect.isfunction):
        params = inspect.signature(build).parameters
        if name == "device_list":
            markups = [build([DEVICE], "view_dev_", with_sections=True)]
        elif name == "default_tolerance":  # callbacks are given by the caller
            markups = [build("add_norm_default", 5, "back_home"), build("norm_def_kit", 5, "cfg_kit")]
        elif params:
            markups = [build("kit")]
        else:
            markups = [build()]
        for markup in markups:
            for row in getattr(markup, "inline_keyboard", []):
                data |= {b.callback_data for b in row}
    return data


def test_every_button_has_a_handler():
    unrouted = {d for d in all_callbacks() if callbacks._route(d)[0] is None}
    assert not unrouted


def test_every_text_step_has_a_handler():
    for step in ("add_device_id", "add_room", "add_outdoor_name", "add_norm_target",
                 "add_norm_tolerance", "rename_device", "temp", "hum", "norm_target", "norm_tolerance"):
        assert step in text.STEPS


def test_status_escapes_names(monkeypatch):
    monkeypatch.setattr(api, "fetch_devices", lambda: [DEVICE])
    query = Fake()
    run(callbacks.views.show_devices_status(query))
    assert "my\\_room \\*1\\*" in query.shown[0]
    assert query.answers == ["✅ Оновлено"]


def test_add_indoor_device_wizard(monkeypatch):
    created = []
    monkeypatch.setattr(api, "create_device", created.append)
    ctx, chat = context(), Fake()
    run(add_device.start(chat, ctx))
    run(add_device.on_device_id(chat, ctx, "bad id"))
    assert "pending_device" not in ctx.user_data          # rejected, still waiting
    run(add_device.on_device_id(chat, ctx, "sim-kitchen"))
    run(add_device.choose_indoor(chat, ctx))
    assert ctx.user_data["waiting_for"] == ("add_room", None)
    run(add_device.on_room(chat, ctx, "Кухня"))
    assert created == [{"device_id": "sim-kitchen", "type": "indoor", "name": "Кухня", "room": "Кухня",
                        "target_temperature": 22.0, "target_humidity": 50.0}]
    assert ctx.user_data == {}


def test_add_outdoor_device_without_name(monkeypatch):
    created = []
    monkeypatch.setattr(api, "create_device", created.append)
    ctx, chat = context(), Fake()
    run(add_device.on_device_id(chat, ctx, "out-1"))
    run(add_device.choose_outdoor(chat, ctx))
    run(add_device.choose_sunny(chat, ctx))
    run(add_device.skip_outdoor_name(chat, ctx))
    run(add_device.skip_norm(chat, ctx))
    assert created[0]["name"] == "Зовнішній (сонячна сторона)" and created[0]["sunny_side"] is True
    assert "temperature_tolerance" not in created[0]


def test_add_outdoor_device_with_norm(monkeypatch):
    created = []
    monkeypatch.setattr(api, "create_device", created.append)
    ctx, chat = context(), Fake()
    run(add_device.on_device_id(chat, ctx, "out-2"))
    run(add_device.choose_outdoor(chat, ctx))
    run(add_device.choose_shady(chat, ctx))
    run(add_device.ask_outdoor_name(chat, ctx))
    run(text.text_message_handler(update(chat, "Балкон"), ctx))
    run(add_device.ask_norm(chat, ctx))
    run(text.text_message_handler(update(chat, "-60"), ctx))     # out of range: asked again
    assert ctx.user_data["waiting_for"] == ("add_norm_target", None)
    run(text.text_message_handler(update(chat, "-5,5"), ctx))
    run(text.text_message_handler(update(chat, "4"), ctx))
    assert created == [{"device_id": "out-2", "type": "outdoor", "sunny_side": False, "name": "Балкон",
                        "target_temperature": -5.5, "temperature_tolerance": 4.0}]
    assert "-5.5 ± 4°C (-9.5…-1.5°C)" in chat.shown[-1]
    assert ctx.user_data == {}


def test_change_and_clear_outdoor_norm(monkeypatch):
    calls = []
    monkeypatch.setattr(api, "set_temperature_norm", lambda *a: calls.append(("set", *a)))
    monkeypatch.setattr(api, "clear_temperature_norm", lambda *a: calls.append(("clear", *a)))
    ctx, chat = context(), Fake()
    run(device_settings.ask_norm(chat, ctx, "out-1"))
    run(text.text_message_handler(update(chat, "18"), ctx))
    run(callbacks.button_handler(callback(chat, "norm_def_out-1"), ctx))   # default ± 5
    run(callbacks.button_handler(callback(chat, "clr_n_out-1"), ctx))
    assert calls == [("set", "out-1", 18.0, 5.0), ("clear", "out-1")]


def test_wizard_without_device_id_restarts():
    ctx, chat = context(), Fake()
    run(add_device.choose_indoor(chat, ctx))
    assert "Втрачено" in chat.shown[0]


@pytest.mark.parametrize("value, ok", [("22,5", True), ("41", False), ("abc", False)])
def test_temperature_input(monkeypatch, value, ok):
    sent = []
    monkeypatch.setattr(api, "set_target", lambda *a: sent.append(a))
    ctx, chat = context(), Fake()
    ctx.user_data["waiting_for"] = ("temp", "kit")
    run(text.STEPS["temp"](chat, ctx, value, "kit"))
    assert (sent == [("kit", "temperature", 22.5)]) is ok
