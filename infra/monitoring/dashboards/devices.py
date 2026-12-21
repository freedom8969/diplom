"""IoT Devices & Climate: what the user of the system cares about - sensors,
temperature and humidity against the targets set in the bot."""
from grafana import (ONLINE_DEVICES, REAL_DEVICES_SQL as REAL, Dashboard, dashed, sql_stat,
                     sql_timeseries, sql_variable, stat, table)

DEVICE_TABLE = f"""
SELECT d.name AS "назва", d.device_id, d.type AS "тип", d.room AS "кімната",
       t.temperature AS "температура, °C",
       CASE WHEN d.type = 'indoor' THEN d.target_temperature || ' °C'
            WHEN d.temperature_tolerance IS NOT NULL
            THEN d.target_temperature || ' ± ' || d.temperature_tolerance || ' °C'
       END AS "ціль / норма",
       t.humidity AS "вологість, %",
       CASE WHEN d.type = 'indoor' THEN d.target_humidity END AS "ціль, %",
       a.avg_temp AS "сер. темп. 24 год",
       extract(epoch FROM now() - t.time)::int AS "останні дані, с тому"
FROM devices d
LEFT JOIN LATERAL (SELECT temperature, humidity, time FROM telemetry
                   WHERE telemetry.device_id = d.device_id ORDER BY time DESC LIMIT 1) t ON TRUE
LEFT JOIN LATERAL (SELECT round(avg(temperature)::numeric, 1) AS avg_temp FROM telemetry
                   WHERE telemetry.device_id = d.device_id AND time > now() - interval '24 hours') a ON TRUE
WHERE {REAL.replace('device_id', 'd.device_id')}
ORDER BY d.created_at"""

LAST_DATA_COLUMN = {"matcher": {"id": "byName", "options": "останні дані, с тому"}, "properties": [
    {"id": "displayName", "value": "останні дані"},
    {"id": "unit", "value": "dtdurations"},
    {"id": "mappings", "value": [{"type": "special", "options": {
        "match": "null", "result": {"text": "ще не надсилав", "color": "text"}}}]},
    {"id": "custom.cellOptions", "value": {"type": "color-text"}},
    {"id": "thresholds", "value": {"mode": "absolute", "steps": [
        {"color": "green", "value": None}, {"color": "orange", "value": 30},
        {"color": "red", "value": 60}]}}]}

TARGET_LINE = dashed("ціль", (8, 6))
TARGET_LINE["properties"].append({"id": "color", "value": {"mode": "fixed", "fixedColor": "#8e8e8e"}})


def all_devices(column: str) -> str:
    return f"""
SELECT $__timeGroupAlias(time, $__interval), device_id AS metric, avg({column}) AS value
FROM telemetry WHERE $__timeFilter(time) AND {column} IS NOT NULL AND {REAL}
GROUP BY 1, 2 ORDER BY 1"""


def one_device(column: str, label: str) -> str:
    return f"""
SELECT $__timeGroupAlias(time, $__interval), avg({column}) AS "{label}",
       (SELECT target_{column} FROM devices WHERE device_id = '$device') AS "ціль"
FROM telemetry WHERE $__timeFilter(time) AND device_id = '$device' AND {column} IS NOT NULL
GROUP BY 1 ORDER BY 1"""


def build() -> Dashboard:
    d = Dashboard("iot-devices", "IoT Devices & Climate", ["iot", "devices"], time_from="now-6h")
    d.variables = [sql_variable("device", "Пристрій", f"""
SELECT device_id AS __value, name || ' (' || device_id || ')' AS __text
FROM devices WHERE {REAL} ORDER BY created_at""")]

    d.row("Огляд")
    d.place([
        (6, sql_stat("Зареєстровано пристроїв", f"SELECT count(*) FROM devices WHERE {REAL}")),
        (6, stat("Онлайн (дані < 60 с)", ONLINE_DEVICES, unit="none", decimals=0,
                 thresholds=[{"color": "green", "value": None}])),
        (6, stat("Віртуальних датчиків (sim-*)", "sum(sim_devices_active) or vector(0)", unit="none",
                 decimals=0, thresholds=[{"color": "purple", "value": None}],
                 desc="device-simulator: двійники прошивки для пристроїв з ID sim-*")),
        (6, stat("Повідомлень за хвилину",
                 'sum(rate(iot_messages_processed_total{status="success"}[5m])) * 60', unit="none",
                 decimals=0, thresholds=[{"color": "blue", "value": None}])),
    ], 4)
    d.place([(24, table("Пристрої (як у Telegram-боті)", DEVICE_TABLE, overrides=[LAST_DATA_COLUMN]))], 10)
    d.place([
        (12, sql_timeseries("Температура: усі пристрої", all_devices("temperature"), "celsius")),
        (12, sql_timeseries("Вологість: усі пристрої", all_devices("humidity"), "humidity")),
    ], 9)

    d.row("Пристрій: $device", repeat="device")
    d.place([
        (12, sql_timeseries("Температура і ціль", one_device("temperature", "температура"), "celsius",
                            [TARGET_LINE])),
        (12, sql_timeseries("Вологість і ціль", one_device("humidity", "вологість"), "humidity",
                            [TARGET_LINE])),
    ], 8)
    return d
