# IoT SRE Monitoring

Wokwi (ESP32) → ngrok → EMQX → ingestion-service (FastAPI) → TimescaleDB,
керування через Telegram-бот, спостережуваність — Prometheus/Grafana/Alertmanager,
автоскейлінг — KEDA, деплой — ArgoCD (GitOps).

| Каталог | Вміст |
| :--- | :--- |
| `firmware/` | прошивка ESP32 для Wokwi |
| `services/ingestion-service` | MQTT → БД, автоматика клімату, REST API, MQTT auth/ACL для EMQX |
| `services/telegram-bot` | інтерфейс керування пристроями |
| `services/device-simulator` | віртуальні датчики `sim-*` у кластері |
| `infra/manifests` | K8s-маніфести (ArgoCD-застосунок `iot-infrastructure`) |
| `infra/monitoring` | алерти, SLO, дашборди (застосунок `iot-monitoring-rules`) + Helm values |
| `infra/chaos`, `load-tests` | chaos-сценарії та профілі навантаження |
| `infra/argocd`, `infra/kind`, `infra/ingress` | GitOps (app of apps), кластер, ingress |
| `infra/secrets` | як влаштовані секрети (усі значення — у `.env` поза git) |
| `scripts/` | розгортання, секрети, запуск експериментів |
| `results/` | результати всіх прогонів експериментів |
| `docs/` | SLI/SLO, методика й результати експериментів, runbooks |

## Розгортання з нуля (на будь-якому ПК)

Потрібно: Docker (Linux, або Docker Desktop на macOS/Windows+WSL2), `kind`,
`kubectl`, `python3` з `pyyaml` (`pip install pyyaml`), вільні порти 80, 443,
1883, ~8 ГБ RAM для Docker.

```bash
git clone https://github.com/freedom8969/diplom.git && cd diplom
cp /шлях/до/збереженого/.env .env   # усі токени й паролі (не в git)
./scripts/bootstrap.sh              # ~15 хв при першому запуску
```
Наприкінці скрипт виводить рядок для `/etc/hosts`. Дашборди Grafana, алерти й
результати експериментів підтягуються автоматично.

**Секрети.** Усі токени, ключі й паролі — в одному файлі `.env`, який
зберігається окремо від репозиторію. Шаблон з описом змінних —
[`.env.example`](.env.example); з працюючого кластера `.env` збирає
`./scripts/export-env.sh`; після зміни `.env` — `./scripts/apply-secrets.sh`.
Деталі: [infra/secrets/README.md](infra/secrets/README.md).

Усі ресурси кластера описані в git і синхронізуються ArgoCD (app of apps).

Скрипт робить лише те, що неможливо описати в самому кластері: створює кластер
kind (`infra/kind/cluster.yaml`), збирає й завантажує образи сервісів,
встановлює ArgoCD і застосовує `infra/argocd/root.yaml`. Далі ArgoCD розгортає:

| Застосунок | Джерело |
| :--- | :--- |
| `argocd` | upstream `install.yaml` v3.5.3 (самокерування) |
| `ingress-nginx` | Helm 4.15.1 + `infra/ingress/ingress-nginx-values.yaml` |
| `kube-prometheus-stack` | Helm 91.7.0 + `infra/monitoring/prometheus-values.yaml` |
| `keda` | Helm 2.21.0 |
| `chaos-mesh` | Helm 2.8.9 + `infra/chaos/chaos-mesh-values.yaml` |
| `iot-infrastructure` | `infra/manifests/` (EMQX, TimescaleDB, сервіси, ngrok) |
| `iot-monitoring-rules` | `infra/monitoring/` (алерти, SLO, дашборди, datasource, ServiceMonitor ArgoCD, ingress) |

## Доступ до сервісів (без port-forward)

Усі веб-інтерфейси працюють через ingress-nginx; порти 80/443 вузла kind
опубліковані на хості (`infra/kind/cluster.yaml`). Один раз додайте в `/etc/hosts`:
```
127.0.0.1  grafana.local prometheus.local alertmanager.local argocd.local emqx.local api.iot.local ngrok.local chaos.local
```
(кластер, створений до появи `extraPortMappings`, доступний лише за IP вузла:
`kubectl get nodes -o wide`, зазвичай `172.18.0.2`.)

| Адреса | Сервіс |
| :--- | :--- |
| http://grafana.local | Grafana, папка **IoT** |
| http://prometheus.local, http://alertmanager.local | Prometheus, Alertmanager |
| http://argocd.local | ArgoCD |
| http://emqx.local | дашборд EMQX |
| http://api.iot.local/docs | ingestion API (Swagger) |
| http://ngrok.local | інспектор ngrok: поточна публічна адреса брокера |
| http://chaos.local | дашборд Chaos Mesh |

Логін усюди `admin`, паролі — у `.env`: Grafana — `GRAFANA_ADMIN_PASSWORD`,
ArgoCD — `ARGOCD_ADMIN_PASSWORD`, EMQX — `EMQX_DASHBOARD_PASSWORD`; Prometheus,
Alertmanager, Chaos Mesh, ngrok і API (власного входу не мають) закриті basic
auth на ingress — `WEB_USER` / `WEB_PASSWORD`.

## Підключення Wokwi

ngrok працює в кластері (`infra/manifests/ngrok.yaml`), тунелює EMQX:1883.
Токен — `NGROK_AUTHTOKEN` у `.env`. ngrok на ноутбуці має бути
зупинений: безкоштовний план дозволяє лише одну сесію.
Адреса для прошивки (змінюється лише при перезапуску пода ngrok):
```bash
./scripts/ngrok-url.sh
```
Пристрій спершу треба зареєструвати в боті: EMQX пускає лише MQTT-username,
що збігається із зареєстрованим `device_id`.

### Віртуальні датчики (без Wokwi)

`device-simulator` (`services/device-simulator`) запускає «цифрових двійників»
прошивки ESP32 прямо в кластері. Додайте датчик у Telegram-боті з `device_id`,
що починається з `sim-` (наприклад, `sim-kitchen`): за ~10 с він почне
надсилати телеметрію й виконувати команди котла/зволожувача так само, як
прошивка. Видалення в боті зупиняє двійника. Датчики Wokwi (інші ID) працюють
паралельно, як і раніше.

Для локальних MQTT-клієнтів брокер доступний і напряму: `127.0.0.1:1883`
(старий кластер без port mappings — `172.18.0.2:31883`).

## Дашборди Grafana

Генеруються кодом (`infra/monitoring/dashboards/build.py` →
`infra/monitoring/grafana-dashboard.yaml`) і потрапляють у Grafana через ArgoCD;
стандартні дашборди kube-prometheus-stack вимкнені.

| Дашборд | Для чого |
| :--- | :--- |
| **IoT SRE Overview** (домашній) | SLO та error budget, burn rate, конвеєр телеметрії, активні алерти |
| **IoT Devices & Climate** | пристрої як у боті, температура/вологість проти цілей, по кожному пристрою |
| **IoT Platform** | стан застосунків ArgoCD, EMQX (клієнти, потоки, втрати, автентифікація), KEDA, Kubernetes, розмір БД |
| **IoT Experiments** | методика, опис і гіпотеза кожного тесту, full vs baseline, графіки всіх chaos- і навантажувальних прогонів |

Змінили дашборд — `python3 infra/monitoring/dashboards/build.py`, commit, push.

## Сповіщення в Telegram

Алерти з міткою `audience: user` (`infra/monitoring/alert-rules.yaml`,
`slo-rules.yaml`) Alertmanager надсилає власнику через того ж бота, у чат
`TELEGRAM_ALERT_CHAT_ID` з `.env`. Тексти написані для мешканця: що сталося,
що це означає для клімату, що зробити; після відновлення приходить ✅.

| Алерт | Коли |
| :--- | :--- |
| Датчик «…» не на зв'язку | немає даних від датчика понад 2 хв |
| Холодно / Жарко: «…» | температура відхиляється від заданої більш ніж на 3 °C 15 / 30 хв |
| Сухе повітря / Висока вологість: «…» | вологість відхиляється від заданої більш ніж на 10 % 30 хв |
| Вище / Нижче норми: «…» (зовнішні датчики) | температура 5 хв поза нормою, яку користувач задав у боті (наприклад, 20 ± 5 °C) |
| Система керування кліматом не працює, немає зв'язку з датчиками | ingestion-service або MQTT недоступні (замість десятка «датчик офлайн») |
| Історія показників тимчасово не зберігається | БД недоступна, дані в буфері |
| Частина показників датчиків втрачається | fast burn availability SLO |

Норму температури зовнішнього датчика задають під час додавання датчика або
пізніше в «⚙️ Клімат і норми» (там же її змінюють чи вимикають); без норми
сповіщень про температуру для зовнішнього датчика немає.

Технічні алерти (`audience: operator`: затримка, перезапуски подів, повільний
burn rate тощо) у Telegram не йдуть: вони видні в Grafana й на
http://alertmanager.local. Під час chaos-експериментів сповіщення приходять
теж; щоб їх тимчасово вимкнути, створіть silence на http://alertmanager.local.

На іншому ПК: той самий токен Telegram-бота і ngrok не можна використовувати
одночасно у двох кластерах (бот отримує оновлення лише в одному місці,
безкоштовний ngrok дозволяє одну сесію) — зупиніть старий кластер
(`kind delete cluster --name iot-sre-cluster` або `docker stop iot-sre-cluster-control-plane`).

## Навантажувальне тестування

```bash
./scripts/load_test.py --list        # профілі з load-tests/profiles.yaml
./scripts/load_test.py ramp          # прогін із записом результатів
./load-tests/run.sh "10:60,50:120" 1 # швидкий ручний запуск без запису
```
Віртуальні пристрої реєструються через API, підключаються до EMQX під своїм
device_id і після тесту видаляються.

## Chaos-експерименти

```bash
./scripts/chaos_experiment.py ingestion-pod-kill --config full   # один прогін
./scripts/run_matrix.sh                                          # усі сценарії × обидві конфігурації
```

Кожен прогін (chaos і load) потрапляє в `results/` і в TimescaleDB, а звідти
на дашборд Grafana **IoT Experiments (chaos & load)**: опис і гіпотеза кожного
тесту, порівняння full і baseline, графіки кожного прогону. Методика, метрики
й висновки: [docs/chaos-experiments.md](docs/chaos-experiments.md).

## Структура коду

| Каталог | Модулі |
| :--- | :--- |
| `services/ingestion-service/app/` | `config`, `db` (пул, схема), `registry` (кеш пристроїв), `write_buffer` (буфер на час недоступності БД), `telemetry` (обробка повідомлення й автоматика), `mqtt_consumer`, `worker` (фоновий старт), `api/` (`devices`, `mqtt_auth`, `health`) |
| `services/telegram-bot/` | `api` (клієнт API), `keyboards`, `ui` (Markdown, стан діалогу), `views` (екрани), `handlers/` (`add_device` — майстер додавання, `device_settings`, маршрутизація кнопок і тексту) |
| `services/device-simulator/` | `simulator.py` — двійник прошивки `firmware/device-1/sketch.ino` |
| `scripts/` | `chaos_experiment.py`, `load_test.py`, `experiments_db.py`; спільне — `lab/` (`cluster`, `loadgen`, `measure`, `results`, `db`) |
| `infra/monitoring/dashboards/` | `build.py` і по модулю на дашборд; спільне — `grafana.py` |

## Тести

```bash
for s in ingestion-service telegram-bot device-simulator; do
  (cd services/$s && pip install -q -r requirements-dev.txt && python -m pytest -q)
done
```
Ті самі тести запускає GitHub Actions (`.github/workflows/ci.yml`) перед збіркою образів.
