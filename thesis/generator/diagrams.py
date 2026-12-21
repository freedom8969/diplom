"""Схеми для пояснювальної записки (чорно-білі, шрифт Liberation Serif ~ Times)."""
import sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

OUT = sys.argv[1]
plt.rcParams["font.family"] = "Liberation Serif"
plt.rcParams["font.size"] = 11


def canvas(w, h):
    fig, ax = plt.subplots(figsize=(w, h), dpi=200)
    ax.set_xlim(0, w * 10)
    ax.set_ylim(0, h * 10)
    ax.axis("off")
    return fig, ax


def box(ax, x, y, w, h, text, fill="#ffffff", bold=False, fs=11, dashed=False):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.3,rounding_size=1.2",
                                fc=fill, ec="black", lw=1.1, ls="--" if dashed else "-"))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs,
            weight="bold" if bold else "normal", wrap=True)
    return (x, y, w, h)


def group(ax, x, y, w, h, title):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.4,rounding_size=2",
                                fc="#f4f4f4", ec="#555555", lw=1, ls="--"))
    ax.text(x + 1, y + h - 1.2, title, ha="left", va="top", fontsize=10, style="italic", color="#333")


def arrow(ax, p1, p2, text="", both=False, fs=9, off=(0, 0.8), rad=0.0):
    ax.add_patch(FancyArrowPatch(p1, p2, arrowstyle="<|-|>" if both else "-|>", mutation_scale=12,
                                 lw=1.0, color="black", connectionstyle=f"arc3,rad={rad}"))
    if text:
        mx, my = (p1[0] + p2[0]) / 2 + off[0], (p1[1] + p2[1]) / 2 + off[1]
        ax.text(mx, my, text, ha="center", va="bottom", fontsize=fs,
                bbox=dict(fc="white", ec="none", pad=0.5))


def save(fig, name):
    fig.savefig(f"{OUT}/{name}", bbox_inches="tight", facecolor="white")
    plt.close(fig)


# ---------------------------------------------------------------- 1. архітектура
fig, ax = canvas(16, 10)
group(ax, 1, 62, 30, 34, "IoT-рівень")
dev = box(ax, 3, 80, 26, 9, "ESP32 (Wokwi)\nDHT22, PIR, потенціометр")
sim = box(ax, 3, 66, 26, 9, "device-simulator\n(цифрові двійники sim-*)")
group(ax, 35, 4, 122, 92, "Kubernetes-кластер (kind), розгортання ArgoCD (GitOps)")
ngrok = box(ax, 38, 80, 18, 9, "ngrok\n(TCP-тунель)")
emqx = box(ax, 62, 72, 22, 14, "EMQX\nMQTT-брокер\nQoS 1, shared\nsubscription", bold=False)
auth = box(ax, 62, 52, 22, 9, "mqtt-auth\n(автентифікація,\nACL), 2 репліки")
ing = box(ax, 92, 72, 28, 14, "ingestion-service\n(FastAPI, 1–5 реплік)\nвалідація, автоматика,\nбуфер запису")
db = box(ax, 128, 72, 25, 14, "TimescaleDB\nhypertable telemetry,\ndevices, experiments")
bot = box(ax, 92, 50, 28, 11, "telegram-bot\n(інтерфейс\nкористувача)")
prom = box(ax, 92, 26, 28, 11, "Prometheus\nrecording rules SLI/SLO")
am = box(ax, 128, 26, 25, 11, "Alertmanager")
graf = box(ax, 128, 50, 25, 11, "Grafana\n(4 дашборди)")
keda = box(ax, 62, 26, 22, 11, "KEDA\n(автоскейлінг)")
group(ax, 37, 5, 84, 16, "")
chaos = box(ax, 38, 8, 22, 10, "Chaos Mesh\n(ін'єкція відмов)")
argo = box(ax, 66, 8, 22, 10, "ArgoCD\n(app of apps)")
load = box(ax, 94, 8, 24, 10, "генератор\nнавантаження")
user = box(ax, 3, 30, 26, 11, "Користувач\n(Telegram)", fill="#eeeeee")
arrow(ax, (29, 84.5), (38, 84.5), "MQTT")
arrow(ax, (29, 70), (62, 75), "MQTT")
arrow(ax, (56, 84.5), (62, 82))
arrow(ax, (73, 72), (73, 61), "HTTP\n/auth, /acl", both=True, off=(5.5, -3))
arrow(ax, (84, 80), (92, 80), "", both=True)
ax.text(88, 87.5, "телеметрія /\nкоманди", ha="center", fontsize=8)
arrow(ax, (120, 79), (128, 79), "SQL", both=True)
arrow(ax, (106, 61), (106, 72), "REST API", both=True, off=(6, -2))
arrow(ax, (29, 37), (92, 51), "", both=True)
ax.text(48, 43, "Bot API", fontsize=9)
arrow(ax, (106, 37), (106, 50), "", off=(0, 0))
arrow(ax, (120, 31.5), (128, 31.5))
arrow(ax, (140.5, 37), (140.5, 50))
arrow(ax, (128, 28), (29, 33), "сповіщення", rad=-0.12, off=(0, -7))
arrow(ax, (92, 31.5), (84, 31.5), "")
arrow(ax, (84, 37), (92, 72), "")
ax.text(86, 44, "масштабує", fontsize=9, rotation=76)
arrow(ax, (140.5, 61), (140.5, 72), "", both=False)
ax.text(123, 13, "службові компоненти:\nвідмови, деплой,\nнавантаження", fontsize=9, style="italic", va="center")
save(fig, "arch.png")

# ---------------------------------------------------------------- 2. послідовність обробки
fig, ax = canvas(16, 10.5)
lanes = ["Пристрій\nESP32", "EMQX", "mqtt-auth", "ingestion-\nservice", "Кеш реєстру", "Буфер /\nTimescaleDB"]
xs = [10, 37, 64, 91, 118, 145]
for x, name in zip(xs, lanes):
    box(ax, x - 10, 94, 20, 9, name, fill="#eeeeee", fs=10)
    ax.plot([x, x], [4, 94], color="#888", lw=0.8, ls="--")
steps = [
    (0, 1, "CONNECT (username = device_id)"),
    (1, 2, "POST /auth"),
    (2, 1, "allow (кеш реєстру)"),
    (0, 1, "PUBLISH infra/<id>/telemetry, QoS 1"),
    (1, 2, "POST /acl (publish)"),
    (2, 1, "allow"),
    (1, 3, "доставка ($share/ingestion, одній репліці)"),
    (3, 4, "get(device_id)"),
    (4, 3, "Device(type, target_t, target_h)"),
    (3, 5, "INSERT або буферизація"),
    (5, 3, "success / buffered"),
    (3, 1, "PUBLISH infra/<id>/control"),
    (1, 0, "{boiler, humidifier, dehumidifier}"),
]
y = 88
for a, b, t in steps:
    arrow(ax, (xs[a], y), (xs[b], y), t, fs=9, off=(0, 0.3))
    y -= 6.5
save(fig, "sequence.png")

# ---------------------------------------------------------------- 3. GitOps
fig, ax = canvas(16, 7)
devp = box(ax, 2, 50, 22, 10, "Розробник\n(git push)", fill="#eeeeee")
repo = box(ax, 32, 50, 26, 10, "GitLab-репозиторій\n(код + маніфести)")
ci = box(ax, 32, 30, 26, 11, "GitLab CI\npytest → docker build")
reg = box(ax, 32, 8, 26, 10, "Container Registry\n(тег = SHA коміту)")
root = box(ax, 70, 50, 26, 10, "ArgoCD: root\n(app of apps)")
arrow(ax, (24, 55), (32, 55))
arrow(ax, (45, 50), (45, 41))
arrow(ax, (45, 30), (45, 18))
arrow(ax, (58, 55), (70, 55), "pull, sync")
apps = ["argocd (self-manage)", "ingress-nginx", "kube-prometheus-stack", "keda", "chaos-mesh",
        "iot-infrastructure", "iot-monitoring-rules"]
for i, a in enumerate(apps):
    yy = 62 - i * 8.6
    box(ax, 110, yy, 44, 6.4, a, fs=10)
    arrow(ax, (96, 55), (110, yy + 3.2))
ax.text(83, 6, "self-heal: ручні зміни в кластері\nповертаються до стану з git", ha="center", fontsize=9, style="italic")
save(fig, "gitops.png")

# ---------------------------------------------------------------- 4. схема БД
fig, ax = canvas(16, 7.5)


def table(ax, x, y, title, cols, w=34):
    h = 5 * (len(cols) + 1)
    ax.add_patch(plt.Rectangle((x, y - h), w, h, fc="white", ec="black", lw=1.1))
    ax.add_patch(plt.Rectangle((x, y - 5), w, 5, fc="#dddddd", ec="black", lw=1.1))
    ax.text(x + w / 2, y - 2.5, title, ha="center", va="center", weight="bold", fontsize=10.5)
    for i, c in enumerate(cols):
        ax.text(x + 1, y - 7.5 - 5 * i, c, ha="left", va="center", fontsize=9.5)
    return h


table(ax, 2, 72, "devices", ["PK device_id VARCHAR(64)", "name VARCHAR(128)", "type (indoor/outdoor)",
                                "room VARCHAR(128)", "sunny_side BOOLEAN", "target_temperature DOUBLE",
                                "target_humidity DOUBLE", "created_at TIMESTAMPTZ"], w=38)
table(ax, 52, 72, "telemetry (hypertable)", ["time TIMESTAMPTZ", "FK device_id VARCHAR(64)", "temperature DOUBLE",
                                            "humidity DOUBLE", "cpu_load DOUBLE", "motion_alert BOOLEAN",
                                            "індекс (device_id, time DESC)"], w=40)
table(ax, 104, 72, "experiment_runs", ["PK run_id", "scenario, config, version", "sent, stored, lost",
                                         "delivery_ratio, mttr_s", "p95_before_ms, p95_max_ms",
                                         "budget_burn_rate", "опис, гіпотеза, valid"], w=40)
table(ax, 104, 30, "experiment_series", ["FK run_id", "t (с від збою)", "stored_rate, errors, p95",
                                           "replicas, mqtt_connected"], w=40)
arrow(ax, (40, 64), (52, 59), "1 : N", off=(0, 0.5))
arrow(ax, (124, 32 + 3), (124, 37), "", )
ax.text(126, 33.5, "1 : N", fontsize=9)
save(fig, "er.png")

# ---------------------------------------------------------------- 5. плавна деградація
fig, ax = canvas(16, 6)
n = box(ax, 4, 24, 34, 14, "Нормальний режим\nINSERT кожного рядка\n→ status = success")
b = box(ax, 62, 24, 34, 14, "Буферизація\n(circuit breaker відкритий)\nрядок → deque у пам'яті\n→ status = buffered")
f = box(ax, 120, 24, 34, 14, "Дозапис\nфоновий потік, пакети\nWRITE_BATCH_SIZE\n→ success для пакета")
arrow(ax, (38, 34), (62, 34), "помилка БД\n(OperationalError)", off=(0, 0.6))
arrow(ax, (96, 34), (120, 34), "БД доступна\n(перевірка щосекунди)", off=(0, 0.6))
arrow(ax, (137, 24), (21, 24), "буфер порожній", rad=-0.25, off=(0, -16))
arrow(ax, (79, 38), (79, 50), "")
ax.text(79, 51, "буфер ≥ WRITE_BUFFER_MAX → status = error", ha="center", fontsize=9.5)
arrow(ax, (126, 38), (90, 38), "нова помилка БД", rad=0.35, off=(0, 6))
save(fig, "degrade.png")
print("ok")
