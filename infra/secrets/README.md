# Секрети кластера

Усі токени, ключі й паролі зберігаються в **одному файлі `.env`**, який
**не потрапляє в git** (`.gitignore`) і зберігається окремо, наприклад у
менеджері паролів. У репозиторії є лише шаблон [`.env.example`](../../.env.example)
з описом кожної змінної.

```
.env  ──scripts/apply-secrets.sh──▶  Kubernetes Secrets  ──▶  pods
```

`scripts/bootstrap.sh` викликає `apply-secrets.sh` сам; вручну його запускають
після зміни `.env`. Скрипт ідемпотентний, значень не друкує й перезапускає поди,
що читають секрети.

| Змінна в `.env` | Secret | Хто використовує |
| :--- | :--- | :--- |
| `GITLAB_USERNAME`, `GITLAB_TOKEN` | `argocd/gitlab-maksik-diplom-repo` | ArgoCD (доступ до репозиторію) |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USER_IDS` | `iot-infra/telegram-secret` | telegram-bot |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALERT_CHAT_ID` | `monitoring/alertmanager-telegram` | Alertmanager (сповіщення в Telegram) |
| `NGROK_AUTHTOKEN` | `iot-infra/ngrok-authtoken` | ngrok (тунель для Wokwi) |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | `iot-infra/timescaledb-secret`, `monitoring/grafana-timescaledb` | TimescaleDB, ingestion-service, Grafana |
| `MQTT_SERVICE_USERNAME`, `MQTT_SERVICE_PASSWORD` | `iot-infra/ingestion-mqtt-credentials` | ingestion-service, mqtt-auth |
| `REGISTRATION_API_TOKEN` | `iot-infra/api-token` | ingestion API (зміни пристроїв), бот, навантажувальні тести |
| `GRAFANA_ADMIN_USER`, `GRAFANA_ADMIN_PASSWORD` | `monitoring/grafana-admin` | Grafana |
| `EMQX_DASHBOARD_PASSWORD` | `iot-infra/emqx-dashboard` | дашборд EMQX (користувач `admin`) |
| `ARGOCD_ADMIN_PASSWORD` | bcrypt-хеш в `argocd/argocd-secret` | ArgoCD (користувач `admin`) |
| `WEB_USER`, `WEB_PASSWORD` | `web-basic-auth` у `monitoring`, `chaos-mesh`, `iot-infra` | basic auth на ingress: Prometheus, Alertmanager, Chaos Mesh, інспектор ngrok, API |

Інших паролів і токенів у проєкті немає: MQTT-пристрої автентифікуються
своїм `device_id` (реєстрація в боті), внутрішні сервіси спілкуються в
кластері без паролів.

## Як отримати `.env`

- **Новий запуск:** `cp .env.example .env` і заповнити значення (паролі:
  `openssl rand -hex 16`).
- **З працюючого кластера:** `./scripts/export-env.sh` збирає `.env` з живих
  секретів (права 600), а паролі, яких у кластері ще немає (`WEB_PASSWORD`,
  `REGISTRATION_API_TOKEN`, EMQX), генерує. Далі `./scripts/apply-secrets.sh`.
  Збережіть файл окремо від репозиторію.

## Чому секретів більше немає в git

Раніше секрети лежали в маніфестах. Вони лишаються в **історії git**, тому
після переходу на `.env` їх варто **перевипустити**: токен бота
(@BotFather → `/revoke`), токен ngrok (dashboard.ngrok.com), GitLab PAT;
нові значення внести в `.env` і виконати `./scripts/apply-secrets.sh`.
Пароль TimescaleDB задається при створенні бази: у наявній базі його
змінюють командою `ALTER USER postgres PASSWORD '...'` разом із `.env`.

ArgoCD ці Secrets не синхронізує (їх немає в git); `apply-secrets.sh` позначає
їх `Prune=false`, тож синхронізація не видаляє їх.
