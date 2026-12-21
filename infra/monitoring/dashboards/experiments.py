"""IoT Experiments: every chaos experiment and load test - methodology,
description and hypothesis, full vs baseline comparison, time series of every run.

Data: experiment_runs / experiment_series / experiment_latest (scripts/lab/db.py).
Run charts use "seconds from the fault" (chaos) or "seconds from the start"
(load) as the x axis, so runs made on different days lie on top of each other.
"""
from pathlib import Path

import yaml

from grafana import (Dashboard, bars, color, dashed, percent_cell, sql_variable, table, text,
                     trend)

ROOT = Path(__file__).resolve().parents[3]

FAULT_WINDOW = {"matcher": {"id": "byName", "options": "вікно збою"}, "properties": [
    {"id": "color", "value": {"mode": "fixed", "fixedColor": "red"}},
    {"id": "custom.lineWidth", "value": 0},
    {"id": "custom.fillOpacity", "value": 15}]}
SENT = [color("надсилається", "#8e8e8e"), dashed("надсилається")]
CONFIG_COLORS = [color("full", "green"), color("baseline", "orange"), SENT[0], FAULT_WINDOW, SENT[1]]
RUN_COLORS = [SENT[0], color("записано в БД", "green"), color("p95", "orange"),
              color("репліки", "blue"), color("підключені до MQTT", "purple"), SENT[1]]
WRAPPED_DESCRIPTION = [
    {"matcher": {"id": "byName", "options": "значення"}, "properties": [
        {"id": "custom.cellOptions", "value": {"type": "auto", "wrapText": True}}]},
    {"matcher": {"id": "byName", "options": "поле"}, "properties": [
        {"id": "custom.width", "value": 130}]}]

METHODOLOGY = """
**Мета.** Кількісно оцінити, як SRE-практики впливають на надійність конвеєра
телеметрії (пристрій → EMQX → ingestion → TimescaleDB) під час відмов і навантаження.

| | **baseline** | **full** (стан із git) |
| :-- | :-- | :-- |
| Репліки ingestion | 1, KEDA призупинено | 1–5, KEDA |
| Репліки mqtt-auth | 1 | 2 |
| Probes | немає | liveness / readiness / startup |
| ArgoCD self-heal | вимкнено | увімкнено |

**Хід chaos-прогону:** 30 віртуальних пристроїв × 1 повід./с (QoS 1) →
прогрів 120 с → збій (Chaos Mesh) → спостереження 180 с → дані з БД і Prometheus.

**Метрики.** *Доставлено* = записано в БД / надіслано (> 100% — дублікати QoS 1).
*MTTR* — від збою до моменту, коли потік у БД ≥ 90% рівня до збою протягом 30 с
(0 — помітного падіння не було). *p95* — час обробки повідомлення.
*Тижневий бюджет* — яку частку error budget (SLO 99.5%) з'їв інцидент.

**Запуск:** `./scripts/chaos_experiment.py <сценарій> --config full|baseline`,
`./scripts/load_test.py <профіль>`. Результати → `results/` (git) →
`./scripts/experiments_db.py` → цей дашборд.
"""


def scenarios_markdown() -> str:
    """Table of all scenarios and load profiles, from their definitions in git."""
    lines = ["| Сценарій | Збій | Що перевіряє | Гіпотеза |", "| :-- | :-- | :-- | :-- |"]
    for path in sorted((ROOT / "infra" / "chaos" / "experiments").glob("*.yaml")):
        notes = yaml.safe_load(path.read_text())["metadata"].get("annotations", {})
        field = {k: notes.get(f"experiment.iot/{k}", "") for k in ("title", "fault", "checks", "hypothesis")}
        lines.append(f"| **{field['title']}**<br>`{path.stem}` | {field['fault']} | "
                     f"{field['checks']} | {field['hypothesis']} |")
    lines += ["", "**Навантажувальні тести** (`./scripts/load_test.py <профіль>`)", "",
              "| Профіль | Етапи (пристроїв:с) | Що перевіряє | Гіпотеза |", "| :-- | :-- | :-- | :-- |"]
    for name, profile in yaml.safe_load((ROOT / "load-tests" / "profiles.yaml").read_text()).items():
        lines.append(f"| **{profile['title']}**<br>`{name}` | `{profile['stages']}` | "
                     f"{profile['checks']} | {profile['hypothesis']} |")
    return "\n".join(lines)


# --------------------------------------------------------------------------- SQL
def full_vs_baseline(expr: str) -> str:
    """One bar group per scenario: the value of expr for baseline and full."""
    return f"""
SELECT coalesce(min(title), scenario) AS "сценарій",
       max({expr}) FILTER (WHERE config = 'baseline') AS baseline,
       max({expr}) FILTER (WHERE config = 'full') AS "full"
FROM experiment_latest GROUP BY scenario ORDER BY min(t_start)"""


def scenario_series(column: str, fault_marker: str, with_sent: bool = False) -> str:
    """Rows of the latest full and baseline run of $scenario, t rounded to 5 s
    so both runs share the x values; plus the fault window drawn as an area of
    height fault_marker."""
    sent = ',\n       max(target_per_s) AS "надсилається"' if with_sent else ""
    return f"""
WITH x AS (
  SELECT (round(s.t_rel / 5.0) * 5)::int AS t, r.config, s.{column} AS v, s.target_per_s,
         extract(epoch FROM r.t_chaos_end - r.t_inject) AS dur
  FROM experiment_series s JOIN experiment_latest r USING (run_id)
  WHERE r.scenario = '$scenario')
SELECT t AS "t, с",
       avg(v) FILTER (WHERE config = 'full') AS "full",
       avg(v) FILTER (WHERE config = 'baseline') AS baseline{sent},
       CASE WHEN t BETWEEN 0 AND greatest(max(dur), 5) THEN {fault_marker} END AS "вікно збою"
FROM x GROUP BY t ORDER BY t"""


def run_series(variable: str, columns: str) -> str:
    return f"""
SELECT t_rel AS "t, с", {columns}
FROM experiment_series WHERE run_id = '${variable}' ORDER BY t_rel"""


def description(where: str, results: str, load: bool = False) -> str:
    """Field / value table: fault, what is checked, hypothesis, result per config."""
    speed, speed_value = (("макс. потік %s повід./с", "max_throughput_msg_s") if load
                          else ("MTTR %s", "coalesce(mttr_s || ' с', '—')"))
    return f"""
WITH r AS (SELECT * FROM experiment_runs WHERE {where} ORDER BY t_start DESC LIMIT 1),
res AS (SELECT config, format('доставлено %s%%, втрачено %s, {speed}, p95 макс. %s мс, реплік до %s (%s)',
                round((100 * delivery_ratio)::numeric, 2), lost,
                {speed_value}, p95_max_during_ms, max_replicas, version) AS v
        FROM {results})
SELECT "поле", "значення" FROM (
  SELECT 1 AS o, CASE WHEN kind = 'load' THEN 'Навантаження' ELSE 'Збій' END AS "поле",
         coalesce(fault, profile || ' (пристроїв:с)') AS "значення" FROM r
  UNION ALL SELECT 2, 'Що перевіряє', checks FROM r
  UNION ALL SELECT 3, 'Гіпотеза', hypothesis FROM r
  UNION ALL SELECT 4, 'Результат ' || config, v FROM res) q ORDER BY o, "поле" """


RESULTS_TABLE = """
SELECT coalesce(title, scenario) AS "сценарій", config AS "конфігурація", version AS "версія",
       round((100 * delivery_ratio)::numeric, 2) AS "доставлено, %", sent AS "надіслано",
       lost AS "втрачено", mttr_s AS "MTTR, с", p95_before_ms AS "p95 до, мс",
       p95_max_during_ms AS "p95 макс., мс", max_replicas AS "макс. реплік",
       pod_restarts AS "рестарти", weekly_budget_used_pct AS "тижн. бюджет, %",
       coalesce(alerts::text, '{}') AS "алерти (с після збою)", run_id
FROM experiment_latest ORDER BY t_start, config"""

ALL_RUNS = """
SELECT to_char(t_start AT TIME ZONE 'Europe/Kyiv', 'DD.MM HH24:MI') AS "час", kind AS "тип",
       coalesce(title, scenario) AS "тест", config AS "конфігурація", version AS "версія",
       CASE WHEN valid THEN 'так' ELSE 'НІ' END AS "валідний",
       round((100 * delivery_ratio)::numeric, 2) AS "доставлено, %", lost AS "втрачено",
       mttr_s AS "MTTR, с", p95_max_during_ms AS "p95 макс., мс", max_replicas AS "макс. реплік",
       run_id
FROM experiment_runs ORDER BY t_start DESC"""

ONE_RUN = """
WITH r AS (SELECT * FROM experiment_runs WHERE run_id = '$run')
SELECT s.t_rel AS "t, с", {columns}
FROM experiment_series s JOIN r USING (run_id) ORDER BY s.t_rel"""
ONE_RUN_FAULT = ("CASE WHEN r.kind = 'chaos' AND s.t_rel BETWEEN 0 AND "
                 "greatest(extract(epoch FROM r.t_chaos_end - r.t_inject), 5) THEN {v} END AS \"вікно збою\"")

RUN_LABEL = "coalesce(title, scenario) || ' / ' || config"
LOCAL_START = "to_char(t_start AT TIME ZONE 'Europe/Kyiv', 'DD.MM HH24:MI')"


# --------------------------------------------------------------------------- dashboard
def build() -> Dashboard:
    d = Dashboard("iot-experiments", "IoT Experiments (chaos & load)", ["iot", "sre", "chaos"],
                  time_from="now-7d", refresh="")
    d.variables = [
        sql_variable("scenario", "Сценарій", """
SELECT scenario FROM experiment_runs WHERE kind = 'chaos' GROUP BY scenario ORDER BY min(t_start)"""),
        sql_variable("load_run", "Навантажувальний тест", f"""
SELECT run_id AS __value, {RUN_LABEL} || ' / ' || {LOCAL_START} AS __text
FROM experiment_runs WHERE kind = 'load' ORDER BY t_start DESC"""),
        sql_variable("run", "Прогін", f"""
SELECT run_id AS __value, {RUN_LABEL} || ' / ' || version || ' / ' || {LOCAL_START} AS __text
FROM experiment_runs ORDER BY t_start DESC""", multi=False),
    ]

    d.row("Методика")
    d.place([(9, text("Мета, конфігурації, метрики", METHODOLOGY)),
             (15, text("Сценарії та гіпотези (з infra/chaos/experiments, load-tests/profiles.yaml)",
                       scenarios_markdown()))], 22)

    d.row("Підсумок: full vs baseline (останні валідні прогони найновішої версії)")
    d.place([
        (12, bars("Доставлено, %", full_vs_baseline("round((100 * delivery_ratio)::numeric, 2)"), "percent",
                  overrides=CONFIG_COLORS, desc="записано в БД / надіслано; > 100% — дублікати QoS 1")),
        (12, bars("Втрачено повідомлень", full_vs_baseline("lost"), "short", overrides=CONFIG_COLORS)),
    ], 9)
    d.place([
        (12, bars("MTTR, с", full_vs_baseline("mttr_s"), "s", overrides=CONFIG_COLORS,
                  desc="0 — потік у БД не падав нижче 90%")),
        (12, bars("Макс. p95 під час збою, мс", full_vs_baseline("p95_max_during_ms"), "ms",
                  overrides=CONFIG_COLORS)),
    ], 9)
    d.place([(24, table("Результати", RESULTS_TABLE, overrides=[
        percent_cell("доставлено, %"),
        {"matcher": {"id": "byName", "options": "сценарій"},
         "properties": [{"id": "custom.width", "value": 260}]}]))], 14)

    d.row("Сценарій: $scenario", repeat="scenario")
    d.place([
        (6, table("Опис і результат", description(
            "scenario = '$scenario'", "experiment_latest WHERE scenario = '$scenario'"),
            overrides=WRAPPED_DESCRIPTION)),
        (9, trend("Записано в БД, повід./с (вісь X — секунди від збою)",
                  scenario_series("stored_per_s", "max(target_per_s) * 1.1", with_sent=True),
                  "short", minimum=0, overrides=CONFIG_COLORS,
                  desc="Пунктир — скільки надсилають пристрої; червона зона — вікно збою. "
                       "Пік після збою — дописування накопиченого (черга сесій брокера, буфер запису).")),
        (9, trend("p95 обробки, мс", scenario_series("p95_ms", "max(v)"), "ms", log=True,
                  overrides=CONFIG_COLORS)),
    ], 10)
    d.place([
        (8, trend("Готові репліки ingestion", scenario_series("replicas_ready", "max(v) + 0.5"),
                  "none", minimum=0, overrides=CONFIG_COLORS)),
        (8, trend("Підключені до MQTT репліки", scenario_series("mqtt_connected", "max(v) + 0.5"),
                  "none", minimum=0, overrides=CONFIG_COLORS)),
        (8, trend("Помилки обробки, повід./с", scenario_series("error_rate", "greatest(max(v), 1)"),
                  "short", minimum=0, overrides=CONFIG_COLORS)),
    ], 7)

    d.row("Навантажувальний тест: $load_run", repeat="load_run")
    d.place([
        (6, table("Опис і результат", description(
            "run_id = '$load_run'", "experiment_runs WHERE run_id = '$load_run'", load=True),
            overrides=WRAPPED_DESCRIPTION)),
        (9, trend("Потік: надсилається vs записано в БД, повід./с (вісь X — секунди від старту)",
                  run_series("load_run", 'target_per_s AS "надсилається", stored_per_s AS "записано в БД"'),
                  "short", overrides=RUN_COLORS, minimum=0)),
        (9, trend("Автоскейлінг KEDA",
                  run_series("load_run", 'replicas_ready AS "репліки", mqtt_connected AS "підключені до MQTT"'),
                  "none", overrides=RUN_COLORS, minimum=0,
                  desc="Поріг KEDA — 5 повід./с на репліку, максимум 5 реплік")),
    ], 9)
    d.place([(24, trend("p95 обробки, мс", run_series("load_run", 'p95_ms AS "p95"'), "ms",
                        overrides=RUN_COLORS, log=True))], 6)

    d.row("Усі прогони (історія, включно з попередніми версіями та невалідними)")
    open_run = {"matcher": {"id": "byName", "options": "run_id"}, "properties": [{"id": "links", "value": [{
        "title": "Графіки прогону",
        "url": "/d/iot-experiments?var-run=${__value.raw}&${scenario:queryparam}&${load_run:queryparam}"}]}]}
    d.place([(24, table("Прогони — клік по run_id відкриває графіки прогону нижче", ALL_RUNS,
                        overrides=[percent_cell("доставлено, %"), open_run]))], 10)

    d.row("Прогін: $run")
    d.place([
        (6, table("Опис і результат", description("run_id = '$run'", "experiment_runs WHERE run_id = '$run'"),
                  overrides=WRAPPED_DESCRIPTION)),
        (9, trend("Потік, повід./с (вісь X — секунди від збою / старту)", ONE_RUN.format(
            columns='s.target_per_s AS "надсилається", s.stored_per_s AS "записано в БД", '
                    + ONE_RUN_FAULT.format(v="r.msg_per_s_target * 1.1")),
            "short", overrides=RUN_COLORS + [FAULT_WINDOW], minimum=0)),
        (9, trend("p95, мс / репліки", ONE_RUN.format(columns='s.p95_ms AS "p95", s.replicas_ready AS "репліки"'),
                  "ms", overrides=RUN_COLORS + [{"matcher": {"id": "byName", "options": "репліки"}, "properties": [
                      {"id": "unit", "value": "none"}, {"id": "custom.axisPlacement", "value": "right"}]}])),
    ], 9)
    return d
