"""IoT SRE Overview (home dashboard): SLO and error budget, the telemetry
pipeline, current state of the system."""
from grafana import (DEVICE_AGE, EXPERIMENT_WINDOWS, FIRING_ALERTS, ONLINE_DEVICES, Dashboard,
                     color, prom, prom_table, stat, timeseries)

INGESTION = 'namespace="iot-infra",deployment="ingestion-service"'
SLO = 0.995  # availability objective, docs/slo-sli.md
BUDGET_STEPS = [{"color": "red", "value": None}, {"color": "orange", "value": 0},
                {"color": "yellow", "value": 0.25}, {"color": "green", "value": 0.5}]


def latency(quantile: str) -> str:
    return f"histogram_quantile({quantile}, sum by (le) (rate(iot_message_processing_seconds_bucket[5m])))"


def build() -> Dashboard:
    d = Dashboard("iot-sre-overview", "IoT SRE Overview", ["iot", "sre"], refresh="10s")
    d.annotations = [FIRING_ALERTS, EXPERIMENT_WINDOWS]

    d.row("SLO (вікно 7 днів)")
    d.place([
        (6, stat("Availability SLI (ціль 99.5%)", "iot:sli_availability:ratio_rate7d",
                 thresholds=[{"color": "red", "value": None}, {"color": "green", "value": SLO}],
                 desc="success / (success + error). Помилки клієнтів не враховуються.")),
        (6, stat("Error budget: availability", "iot:error_budget_remaining:availability_7d",
                 thresholds=BUDGET_STEPS, decimals=1, desc="1 = бюджет не витрачено, 0 = вичерпано")),
        (6, stat("Latency SLI: < 200 мс (ціль 99%)", "iot:sli_latency_good_ratio:rate7d",
                 thresholds=[{"color": "red", "value": None}, {"color": "green", "value": 0.99}])),
        (6, stat("Error budget: latency", "iot:error_budget_remaining:latency_7d",
                 thresholds=BUDGET_STEPS, decimals=1)),
    ], 5)
    d.place([
        (24, timeseries("Burn rate (1 = бюджет витрачається рівно за 7 днів)", [
            prom(f"iot:sli_error_ratio:rate{window} / (1 - {SLO})", window) for window in ("5m", "1h", "6h")
        ], unit="none", thresholds=[{"color": "green", "value": None},
                                    {"color": "orange", "value": 6}, {"color": "red", "value": 14.4}],
            desc="Пороги алертів: 6 (slow burn), 14.4 (fast burn).")),
    ], 8)

    d.row("Конвеєр телеметрії")
    d.place([
        (8, timeseries("Повідомлень/с за статусом", [
            prom("sum by (status) (rate(iot_messages_processed_total[1m]))", "{{status}}")],
            unit="reqps", stack=True, overrides=[
                color("success", "green"), color("error", "red"),
                color("invalid", "orange"), color("rejected_unregistered", "purple")])),
        (8, timeseries("Латентність обробки", [
            prom(latency("0.50"), "p50"), prom(latency("0.95"), "p95"), prom(latency("0.99"), "p99"),
        ], unit="s", thresholds=[{"color": "green", "value": None}, {"color": "red", "value": 0.2}])),
        (8, timeseries("Репліки ingestion-service (KEDA)", [
            prom(f"kube_deployment_status_replicas_available{{{INGESTION}}}", "доступні"),
            prom(f"kube_deployment_spec_replicas{{{INGESTION}}}", "бажані"),
            prom("sum(iot_mqtt_connected)", "підключені до MQTT"),
        ], unit="none")),
    ], 8)

    d.row("Стан системи")
    d.place([
        (5, stat("Пристроїв онлайн (дані < 60 с)", ONLINE_DEVICES,
                 unit="none", decimals=0, thresholds=[{"color": "blue", "value": None}])),
        (5, stat("Реплік ingestion", f"sum(kube_deployment_status_replicas_available{{{INGESTION}}})",
                 unit="none", decimals=0,
                 thresholds=[{"color": "red", "value": None}, {"color": "green", "value": 1}])),
        (14, prom_table("Активні алерти", 'ALERTS{alertstate="firing", alertname!~"Watchdog|InfoInhibitor"}',
                        [{"id": "organize", "options": {
                            "excludeByName": {name: True for name in (
                                "Time", "Value", "__name__", "alertstate", "container", "endpoint",
                                "instance", "job", "prometheus", "service", "uid")},
                            "indexByName": {"alertname": 0, "severity": 1}}}])),
    ], 6)
    last_seen = prom_table("Час з останнього повідомлення від пристрою, с", DEVICE_AGE,
                           [{"id": "reduce", "options": {"reducers": ["lastNotNull"]}}],
                           {"unit": "s", "decimals": 0,
                            "custom": {"cellOptions": {"type": "color-background"}},
                            "thresholds": {"mode": "absolute", "steps": [
                                {"color": "green", "value": None}, {"color": "orange", "value": 30},
                                {"color": "red", "value": 60}]}},
                           labels_as_columns=False)
    d.place([(24, last_seen)], 7)
    return d
