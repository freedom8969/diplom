# Специфікація SLI/SLO для IoT Ingestion Service

## 1. Контекст
`ingestion-service` отримує телеметрію з EMQX (shared subscription
`$share/ingestion/infra/+/telemetry`), зберігає її в TimescaleDB і надсилає
керуючі команди (котел, зволожувач, осушувач) назад на пристрої. Крім того,
він є бекендом автентифікації/авторизації EMQX, тому його недоступність
означає, що нові пристрої не можуть підключитися.

## 2. Класифікація результатів обробки

Метрика `iot_messages_processed_total{status}`:

| status | Значення | Враховується в SLI |
| :--- | :--- | :--- |
| `success` | повідомлення збережено | «добра» подія |
| `error` | збій на нашому боці (БД недоступна, баг) | «погана» подія |
| `invalid` | некоректний JSON / значення поза діапазоном | ні (помилка клієнта, аналог HTTP 4xx) |
| `rejected_unregistered` | невідомий `device_id` | ні |

Помилки клієнтів виключено з SLI: інакше один зламаний пристрій «спалював» би
error budget сервісу, хоча сервіс працює коректно.

## 3. Цілі рівнів обслуговування (SLO)

| Параметр | SLI | SLO | Вікно | Error budget |
| :--- | :--- | :--- | :--- | :--- |
| **Availability** | `success / (success + error)` | **99.5%** | 7 днів | 0.5% (≈ 50 з 10 000 повідомлень) |
| **Latency** | частка повідомлень, оброблених < 200 мс | **99.0%** | 7 днів | 1.0% |

## 4. PromQL (recording rules у `infra/monitoring/slo-rules.yaml`)

```promql
# Availability SLI за 7 днів
iot:sli_availability:ratio_rate7d =
  sum(increase(iot_messages_processed_total{status="success"}[7d]))
  /
  sum(increase(iot_messages_processed_total{status=~"success|error"}[7d]))

# Latency SLI (0.2 — явна межа bucket гістограми в сервісі)
iot:sli_latency_good_ratio:rate7d =
  sum(increase(iot_message_processing_seconds_bucket{le="0.2"}[7d]))
  /
  sum(increase(iot_message_processing_seconds_count[7d]))

# Залишок error budget (1 = не витрачено, 0 = вичерпано)
iot:error_budget_remaining:availability_7d =
  1 - (1 - iot:sli_availability:ratio_rate7d) / (1 - 0.995)
```

## 5. Алерти на швидкість вичерпання бюджету (burn rate)

Burn rate = фактична частка помилок / допустима частка помилок (0.5%).
Використано багатовіконну схему з Google SRE Workbook: довге вікно підтверджує
значущість проблеми, коротке — що вона триває досі (алерт швидко гасне після
відновлення).

| Алерт | Burn rate | Вікна | Сенс |
| :--- | :--- | :--- | :--- |
| `IoTAvailabilitySloFastBurn` (critical) | 14.4 | 1h **і** 5m | при такому темпі бюджет на 7 днів вичерпається за ~12 год |
| `IoTAvailabilitySloSlowBurn` (warning) | 6 | 6h **і** 30m | бюджет вичерпається за ~28 год |

## 6. Допоміжні алерти (`infra/monitoring/alert-rules.yaml`)

- `IngestionServiceDown` — Prometheus не бачить жодного пода сервісу.
- `IngestionMqttDisconnected` — жодна репліка не підключена до брокера.
- `IoTDeviceOffline` — пристрій мовчить > 60 с (`iot_device_last_seen_timestamp_seconds`).
- `HighIngestionLatency` — p95 обробки > 500 мс.
- `IoTPodCrashLooping` — > 3 рестартів пода за 15 хв.
