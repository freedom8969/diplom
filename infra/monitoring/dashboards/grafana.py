"""Building blocks of the Grafana dashboards: layout, panels, targets."""
import json

PROM = {"type": "prometheus", "uid": "prometheus"}
PG = {"type": "grafana-postgresql-datasource", "uid": "timescaledb"}  # TimescaleDB

# Test devices of the load generator and the experiments; hidden from device views.
TEST_DEVICES_PROM = 'device_id!~"exp[0-9]+-.*|load-.*"'
REAL_DEVICES_SQL = "device_id NOT LIKE 'load-%' AND device_id !~ '^exp[0-9]+-'"
# Seconds since the last message of every real device (each ingestion replica
# reports its own series, hence max by device).
DEVICE_AGE = f"time() - max by (device_id) (iot_device_last_seen_timestamp_seconds{{{TEST_DEVICES_PROM}}})"
ONLINE_DEVICES = f"count(({DEVICE_AGE}) < 60) or vector(0)"


# --------------------------------------------------------------------------- annotations
FIRING_ALERTS = {
    "name": "Firing alerts", "enable": True, "datasource": PROM, "iconColor": "red",
    "expr": 'ALERTS{alertstate="firing", alertname=~"IoT.*|Ingestion.*|HighIngestionLatency"}',
    "titleFormat": "{{alertname}}", "step": "30s"}

# Windows of the experiments (scripts/lab/db.py): the fault of a chaos run,
# the whole load test.
EXPERIMENT_WINDOWS = {
    "name": "Експерименти (chaos / load)", "enable": True, "datasource": PG,
    "iconColor": "#8f3bb8",
    "target": {"refId": "Anno", "format": "table", "rawQuery": True, "editorMode": "code",
               "rawSql": """
SELECT extract(epoch FROM CASE WHEN kind = 'load' THEN t_start ELSE t_inject END) * 1000 AS time,
       extract(epoch FROM CASE WHEN kind = 'load' THEN t_end
                               ELSE greatest(t_chaos_end, t_inject + interval '5 s') END) * 1000 AS timeend,
       coalesce(title, scenario) || ' (' || config || ', ' || version || ')' AS text,
       kind AS tags
FROM experiment_runs
WHERE t_end >= $__timeFrom() AND t_start <= $__timeTo()""".strip()}}


class Dashboard:
    """Panels are laid out top to bottom: row() adds a row header, place()
    puts panels side by side (widths add up to 24)."""

    def __init__(self, uid: str, title: str, tags: list[str], time_from="now-1h", refresh="30s"):
        self.uid, self.title, self.tags = uid, title, tags
        self.time_from, self.refresh = time_from, refresh
        self.panels: list[dict] = []
        self.variables: list[dict] = []
        self.annotations: list[dict] = []
        self._y = 0

    def _id(self) -> int:
        return len(self.panels) + 1

    def row(self, title: str, repeat: str = None):
        """repeat: variable name - the row and its panels are repeated per value."""
        panel = {"type": "row", "title": title, "id": self._id(), "collapsed": False,
                 "gridPos": {"h": 1, "w": 24, "x": 0, "y": self._y}}
        if repeat:
            panel["repeat"] = repeat
        self.panels.append(panel)
        self._y += 1

    def place(self, items: list[tuple[int, dict]], height: int):
        """items: (width, panel) placed on one line."""
        x = 0
        for width, panel in items:
            panel["id"] = self._id()
            panel["gridPos"] = {"h": height, "w": width, "x": x, "y": self._y}
            self.panels.append(panel)
            x += width
        self._y += height

    def to_json(self) -> dict:
        return {
            "uid": self.uid, "title": self.title, "tags": self.tags, "timezone": "browser",
            "schemaVersion": 39, "refresh": self.refresh,
            "time": {"from": self.time_from, "to": "now"}, "panels": self.panels,
            "templating": {"list": self.variables}, "annotations": {"list": self.annotations},
            # every dashboard links to all dashboards tagged "iot"
            "links": [{"title": "IoT", "type": "dashboards", "tags": ["iot"], "asDropdown": False,
                       "includeVars": False, "keepTime": True}],
        }


def configmap(name: str, dashboard: Dashboard) -> str:
    """ConfigMap picked up by the Grafana sidecar, shown in the folder "IoT"."""
    body = json.dumps(dashboard.to_json(), ensure_ascii=False, indent=1)
    return ("apiVersion: v1\nkind: ConfigMap\nmetadata:\n"
            f"  name: {name}\n  namespace: monitoring\n  labels:\n    grafana_dashboard: \"1\"\n"
            "  annotations:\n    grafana_folder: IoT\n"
            f"data:\n  {dashboard.uid}.json: |\n"
            + "".join("    " + line + "\n" for line in body.splitlines()))


# --------------------------------------------------------------------------- targets
def prom(expr: str, legend: str = "", instant: bool = False) -> dict:
    return {"datasource": PROM, "expr": expr, "legendFormat": legend,
            "refId": chr(65 + len(legend) % 26), "instant": instant, "range": not instant}


def sql(query: str, fmt: str = "table") -> dict:
    return {"datasource": PG, "refId": "A", "format": fmt, "rawQuery": True,
            "editorMode": "code", "rawSql": query.strip()}


def sql_variable(name: str, label: str, query: str, multi: bool = True) -> dict:
    return {"name": name, "label": label, "type": "query", "datasource": PG,
            "query": query.strip(), "definition": query.strip(), "refresh": 1,
            "multi": multi, "includeAll": multi, "sort": 0,
            "current": {"text": "All", "value": "$__all"} if multi else {}}


# --------------------------------------------------------------------------- field overrides
def color(field: str, value: str) -> dict:
    return {"matcher": {"id": "byName", "options": field},
            "properties": [{"id": "color", "value": {"mode": "fixed", "fixedColor": value}}]}


def dashed(field: str, dash=(6, 4)) -> dict:
    return {"matcher": {"id": "byName", "options": field},
            "properties": [{"id": "custom.lineStyle", "value": {"fill": "dash", "dash": list(dash)}}]}


def percent_cell(field: str) -> dict:
    """Table column in %, red below 95 and green from 99.5 (the SLO)."""
    return {"matcher": {"id": "byName", "options": field}, "properties": [
        {"id": "unit", "value": "percent"}, {"id": "decimals", "value": 2},
        {"id": "custom.cellOptions", "value": {"type": "color-background", "mode": "basic"}},
        {"id": "thresholds", "value": {"mode": "absolute", "steps": [
            {"color": "red", "value": None}, {"color": "orange", "value": 95},
            {"color": "green", "value": 99.5}]}}]}


# --------------------------------------------------------------------------- panels
def stat(title, expr, unit="percentunit", thresholds=None, decimals=3, desc=""):
    return {"type": "stat", "title": title, "description": desc, "datasource": PROM,
            "targets": [prom(expr, instant=True)],
            "fieldConfig": {"defaults": {
                "unit": unit, "decimals": decimals,
                "thresholds": {"mode": "absolute", "steps": thresholds or [
                    {"color": "red", "value": None}, {"color": "green", "value": 0}]},
                "color": {"mode": "thresholds"}}, "overrides": []},
            "options": {"reduceOptions": {"calcs": ["lastNotNull"]}, "colorMode": "background",
                        "graphMode": "none", "textMode": "value"}}


def sql_stat(title, query, unit="none", fixed_color="blue", desc=""):
    return {"type": "stat", "title": title, "description": desc, "datasource": PG,
            "targets": [sql(query)],
            "fieldConfig": {"defaults": {"unit": unit, "decimals": 0,
                                         "color": {"mode": "fixed", "fixedColor": fixed_color}},
                            "overrides": []},
            "options": {"reduceOptions": {"calcs": ["lastNotNull"]}, "colorMode": "background",
                        "graphMode": "none", "textMode": "value"}}


def timeseries(title, targets, unit="short", desc="", stack=False, overrides=None, thresholds=None):
    """Prometheus time series; thresholds are drawn as dashed lines."""
    custom = {"lineWidth": 2, "fillOpacity": 10, "showPoints": "never",
              "stacking": {"mode": "normal" if stack else "none"}}
    defaults = {"unit": unit, "custom": custom}
    if thresholds:
        custom["thresholdsStyle"] = {"mode": "dashed"}
        defaults["thresholds"] = {"mode": "absolute", "steps": thresholds}
    return {"type": "timeseries", "title": title, "description": desc, "datasource": PROM,
            "targets": [dict(t, refId=chr(65 + i)) for i, t in enumerate(targets)],
            "fieldConfig": {"defaults": defaults, "overrides": overrides or []},
            "options": {"legend": {"displayMode": "table", "placement": "bottom",
                                   "calcs": ["mean", "max", "lastNotNull"]},
                        "tooltip": {"mode": "multi"}}}


def sql_timeseries(title, query, unit, overrides=None):
    """Time series from SQL with $__timeFilter (one line per "metric" column value)."""
    return {"type": "timeseries", "title": title, "datasource": PG,
            "targets": [sql(query, fmt="time_series")],
            "fieldConfig": {"defaults": {"unit": unit, "custom": {
                "lineWidth": 2, "fillOpacity": 0, "showPoints": "never", "spanNulls": True}},
                "overrides": overrides or []},
            "options": {"legend": {"displayMode": "table", "placement": "bottom",
                                   "calcs": ["min", "max", "lastNotNull"]},
                        "tooltip": {"mode": "multi"}}}


def trend(title, query, unit, x="t, с", log=False, desc="", overrides=(), minimum=None):
    """Line chart over a numeric x column (seconds from the fault / start)
    instead of time, so runs from different days lie on top of each other."""
    overrides = list(overrides)
    # the x column keeps its own range (negative = before the fault)
    overrides.append({"matcher": {"id": "byName", "options": x},
                      "properties": [{"id": "unit", "value": "none"}]})
    every_y = {"id": "byRegexp", "options": f"^(?!{x}$).*"}
    if log:
        overrides.append({"matcher": every_y, "properties": [
            {"id": "custom.scaleDistribution", "value": {"type": "log", "log": 10}}]})
    elif minimum is not None:
        overrides.append({"matcher": every_y, "properties": [{"id": "min", "value": minimum}]})
    return {"type": "trend", "title": title, "description": desc, "datasource": PG,
            "targets": [sql(query)],
            "fieldConfig": {"defaults": {"unit": unit, "custom": {
                "drawStyle": "line", "lineWidth": 2, "fillOpacity": 0, "showPoints": "never",
                "spanNulls": True, "axisLabel": ""}}, "overrides": overrides},
            "options": {"xField": x, "legend": {"displayMode": "list", "placement": "bottom"},
                        "tooltip": {"mode": "multi"}}}


def table(title, query, overrides=None, desc=""):
    return {"type": "table", "title": title, "description": desc, "datasource": PG,
            "targets": [sql(query)],
            "fieldConfig": {"defaults": {"custom": {"align": "auto", "cellOptions": {"type": "auto"},
                                                    "inspect": True}},
                            "overrides": overrides or []},
            "options": {"showHeader": True, "cellHeight": "sm"}}


def prom_table(title, expr, transformations, field_defaults=None, labels_as_columns=True):
    """Table of an instant Prometheus query. labels_as_columns=False: one
    series per row (reduce it with a "reduce" transformation)."""
    target = prom(expr, instant=True)
    if labels_as_columns:
        target["format"] = "table"
    return {"type": "table", "title": title, "datasource": PROM,
            "targets": [target],
            "transformations": transformations,
            "fieldConfig": {"defaults": field_defaults or {}, "overrides": []},
            "options": {"showHeader": True, "cellHeight": "sm"}}


def bars(title, query, unit, x="сценарій", overrides=(), desc=""):
    """Horizontal grouped bars, one group per value of the x column."""
    return {"type": "barchart", "title": title, "description": desc, "datasource": PG,
            "targets": [sql(query)],
            "fieldConfig": {"defaults": {"unit": unit, "custom": {"fillOpacity": 85, "lineWidth": 0}},
                            "overrides": list(overrides) + [{
                                "matcher": {"id": "byName", "options": x},
                                "properties": [{"id": "custom.axisWidth", "value": 230}]}]},
            "options": {"xField": x, "orientation": "horizontal", "showValue": "always",
                        "groupWidth": 0.75, "barWidth": 0.9, "stacking": "none",
                        "legend": {"displayMode": "list", "placement": "bottom", "showLegend": True},
                        "tooltip": {"mode": "multi"}}}


def text(title, markdown):
    return {"type": "text", "title": title, "options": {"mode": "markdown", "content": markdown}}
