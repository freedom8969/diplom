"""IoT Platform: what the pipeline runs on - GitOps state, the MQTT broker,
autoscaling, Kubernetes and the database."""
from grafana import (EXPERIMENT_WINDOWS, FIRING_ALERTS, Dashboard, prom, prom_table, stat, table,
                     timeseries)

NS = 'namespace="iot-infra"'
KEDA_MSG_PER_REPLICA = 5  # infra/manifests/ingestion-scaledobject.yaml
KEDA_MAX_REPLICAS = 5

ARGO_STATUS_COLORS = {"Synced": "green", "OutOfSync": "orange", "Healthy": "green",
                      "Progressing": "yellow", "Degraded": "red", "Missing": "red",
                      "Suspended": "blue", "Unknown": "orange"}

DB_SIZE = """
SELECT 'база telemetry_db' AS "об'єкт", pg_database_size('telemetry_db') AS "розмір"
UNION ALL SELECT 'телеметрія (hypertable)', hypertable_size('telemetry')
UNION ALL SELECT 'результати експериментів', pg_total_relation_size('experiment_series')
                                            + pg_total_relation_size('experiment_runs')"""


def count_stat(title, expr, color="blue", alert_from=None, desc=""):
    steps = [{"color": color, "value": None}]
    if alert_from is not None:
        steps.append({"color": alert_from[1], "value": alert_from[0]})
    return stat(title, expr, unit="none", decimals=0, thresholds=steps, desc=desc)


def per_second(*series: tuple[str, str]) -> list[dict]:
    """(counter, legend) -> rate over 1 minute."""
    return [prom(f"sum(rate({counter}[1m]))", legend) for counter, legend in series]


def argocd_table():
    return prom_table(
        "Застосунки ArgoCD", "max by (name, sync_status, health_status, dest_namespace) (argocd_app_info)",
        [{"id": "organize", "options": {
            "excludeByName": {"Time": True, "Value": True},
            "indexByName": {"name": 0, "sync_status": 1, "health_status": 2, "dest_namespace": 3},
            "renameByName": {"name": "застосунок", "sync_status": "синхронізація",
                             "health_status": "стан", "dest_namespace": "namespace"}}}],
        {"mappings": [{"type": "value", "options": {
            status: {"color": color, "index": i} for i, (status, color) in enumerate(ARGO_STATUS_COLORS.items())}}],
         "custom": {"cellOptions": {"type": "color-text"}}})


def build() -> Dashboard:
    d = Dashboard("iot-platform", "IoT Platform (GitOps, EMQX, KEDA, Kubernetes)", ["iot", "platform"])
    d.annotations = [FIRING_ALERTS, EXPERIMENT_WINDOWS]

    d.row("GitOps (ArgoCD)")
    d.place([(24, argocd_table())], 10)

    d.row("MQTT-брокер (EMQX)")
    d.place([
        (6, count_stat("Підключених клієнтів", "sum(emqx_live_connections_count)")),
        (6, count_stat("Підписок", "sum(emqx_subscriptions_count)")),
        (6, count_stat("Відкинуто повідомлень за 1 год",
                       "sum(increase(emqx_messages_dropped[1h])) + sum(increase(emqx_delivery_dropped[1h]))",
                       color="green", alert_from=(1, "red"),
                       desc="Втрати на брокері: немає підписників, переповнена черга сесії тощо")),
        (6, count_stat("Відмов автентифікації за 1 год", "sum(increase(emqx_authentication_failure[1h]))",
                       color="green", alert_from=(1, "orange"),
                       desc="Незареєстровані пристрої або неправильний пароль сервісу")),
    ], 4)
    d.place([
        (8, timeseries("Повідомлень/с", per_second(
            ("emqx_messages_received", "отримано від клієнтів"),
            ("emqx_messages_sent", "надіслано підписникам")), unit="reqps")),
        (8, timeseries("Відкинуті повідомлення/с за причиною", per_second(
            ("emqx_delivery_dropped_queue_full", "черга сесії переповнена"),
            ("emqx_messages_dropped_no_subscribers", "немає підписників"),
            ("emqx_delivery_dropped_expired", "прострочені"),
            ("emqx_delivery_dropped_qos", "QoS")), unit="reqps",
            desc="Черга сесії переповнюється, коли ingestion не встигає (сценарій db-network-delay)")),
        (8, timeseries("Автентифікація / авторизація, подій/с", per_second(
            ("emqx_authentication_success", "автентифікація: успіх"),
            ("emqx_authentication_failure", "автентифікація: відмова"),
            ("emqx_authorization_deny", "авторизація: заборонено")), unit="reqps")),
    ], 8)

    d.row("Автоскейлінг (KEDA) та ingestion-service")
    d.place([
        (8, timeseries("Репліки vs навантаження", [
            prom(f'sum(kube_deployment_status_replicas_available{{{NS},deployment="ingestion-service"}})', "репліки"),
            prom(f"clamp(ceil(sum(rate(iot_messages_processed_total[1m])) / {KEDA_MSG_PER_REPLICA}),"
                 f" 1, {KEDA_MAX_REPLICAS})", "розрахунок KEDA: ⌈потік / 5⌉, 1..5"),
        ], unit="none", desc="KEDA: 1 репліка на кожні 5 повід./с, від 1 до 5")),
        (8, timeseries("Стан підключень ingestion", [
            prom("sum(iot_mqtt_connected)", "підключені до MQTT"),
            prom("sum(iot_mqtt_subscribed)", "з активною підпискою"),
        ], unit="none")),
        (8, timeseries("Плавна деградація", [
            prom("sum(iot_write_buffer_size)", "у буфері запису, рядків"),
            prom("sum(rate(iot_messages_buffered_total[1m]))", "буферизується, повід./с"),
        ], unit="none", desc="Коли БД недоступна, телеметрія накопичується в пам'яті й дописується після відновлення")),
    ], 8)

    d.row("Kubernetes (namespace iot-infra)")
    d.place([
        (8, timeseries("CPU подів", [prom(
            f'sum by (pod) (rate(container_cpu_usage_seconds_total{{{NS},container!=""}}[2m]))', "{{pod}}")],
            unit="cores")),
        (8, timeseries("Пам'ять подів", [prom(
            f'sum by (pod) (container_memory_working_set_bytes{{{NS},container!=""}})', "{{pod}}")],
            unit="bytes")),
        (8, timeseries("Перезапуски контейнерів (self-healing)", [prom(
            f"sum by (container) (increase(kube_pod_container_status_restarts_total{{{NS}}}[10m]))",
            "{{container}}")], unit="none")),
    ], 8)
    d.place([
        (8, timeseries("CPU вузла", [prom('1 - avg(rate(node_cpu_seconds_total{mode="idle"}[2m]))', "зайнято")],
                       unit="percentunit")),
        (8, timeseries("Пам'ять вузла", [prom(
            "1 - sum(node_memory_MemAvailable_bytes) / sum(node_memory_MemTotal_bytes)", "зайнято")],
            unit="percentunit")),
        (8, table("Розмір TimescaleDB", DB_SIZE,
                  overrides=[{"matcher": {"id": "byName", "options": "розмір"},
                              "properties": [{"id": "unit", "value": "bytes"}]}],
                  desc="local-path сховище kind не віддає kubelet_volume_stats, тому розмір - з самої БД")),
    ], 7)
    return d
