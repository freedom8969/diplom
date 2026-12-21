REPO = "/home/max/Documents/Maksik/maksik_diplom"

CONCL = [
    ("h1", "ВИСНОВКИ"),
    ("p", "У кваліфікаційній роботі розв’язано актуальне науково-прикладне завдання підвищення надійності "
          "IoT-систем моніторингу інфраструктури шляхом розроблення програмного комплексу на базі Kubernetes із "
          "вбудованими SRE-практиками та кількісного оцінювання їхнього впливу. Основні результати роботи:"),
    ("ol", [
        "Проаналізовано предметну область і встановлено, що надійність IoT-систем моніторингу визначається "
        "поведінкою серверної частини під час часткових відмов, а найнебезпечнішими є приховані та сірі відмови. "
        "Показано, що для IoT-конвеєрів на базі MQTT бракує відкритих відтворюваних стендів і кількісних оцінок "
        "внеску окремих SRE-практик.",
        "На основі порівняльного аналізу обґрунтовано стек технологій: MQTT/EMQX, Python/FastAPI, TimescaleDB, "
        "Kubernetes (kind), Prometheus/Grafana/Alertmanager, KEDA, ArgoCD, Chaos Mesh, Wokwi.",
        "Розроблено архітектуру та реалізовано систему моніторингу й автоматичного керування мікрокліматом: "
        "прошивку ESP32 і цифрові двійники пристроїв, сервіс обробки телеметрії з автоматикою, окремий "
        "резервований сервіс автентифікації MQTT, Telegram-бота. Обсяг коду – близько 4,6 тис. рядків, 26 "
        "модульних тестів виконуються в GitLab CI.",
        "Визначено SLI/SLO доступності (99,5 %) та латентності (99 % повідомлень швидше 200 мс) за 7 днів, бюджет "
        "помилок і багатовіконні burn-rate алерти; реалізовано 15 правил алертингу з поділом на аудиторії та "
        "сповіщеннями мешканцю в Telegram, чотири дашборди Grafana, згенеровані кодом.",
        "Уся інфраструктура описана в git і розгортається з нуля однією командою за ≈15 хв за моделлю GitOps "
        "(ArgoCD, app of apps, self-heal); реалізовано автоскейлінг KEDA, проби Kubernetes і механізм плавної "
        "деградації (кеш реєстру, буфер запису з розмикачем).",
        "Розроблено методику та інструменти автоматизованих chaos- і навантажувальних експериментів: шість "
        "сценаріїв відмов у двох конфігураціях, чотири профілі навантаження, єдиний набір метрик (доставка, MTTR, "
        "p95, витрата бюджету, MTTD), критерій валідності прогону, автоматичну публікацію результатів на "
        "дашборд.",
        "Експериментально встановлено, що SRE-практики зменшили сумарні втрати телеметрії в шести сценаріях з "
        "5414 до 42 повідомлень (у 129 разів), а витрату тижневого бюджету помилок – з 5,97 % до 0,05 %; повна "
        "конфігурація не втратила жодного повідомлення в 5 із 6 сценаріїв, мінімальна доставка становила 99,53 % "
        "проти 71,73 % у baseline. Виявлено й усунено три приховані дефекти архітектури; плавна деградація "
        "усунула втрати під час недоступності БД навіть з однією реплікою та вдвічі знизила p95 (з ≈23 до ≈10 мс). "
        "Визначено ємність системи ≈340 повідомлень/с і її вузьке місце – синхронний запис кожного повідомлення.",
    ]),
    ("p", "Отже, мету роботи досягнуто, усі поставлені завдання виконано. Отримані результати показують, що "
          "надійність IoT-конвеєра визначається не лише кількістю реплік, а передусім структурою залежностей між "
          "компонентами, і що chaos engineering з чітко визначеними SLI є ефективним способом виявлення "
          "архітектурних дефектів, невидимих для моніторингу стану."),
    ("p", "Практичне значення роботи полягає в тому, що розроблена система може застосовуватися для моніторингу "
          "мікроклімату приміщень, а стенд із набором сценаріїв, профілів і дашбордів – як лабораторна база для "
          "навчання практикам SRE та перевірки стійкості сервісів у Kubernetes. Сформульовані рекомендації мають "
          "загальний характер для IoT-платформ на базі MQTT."),
    ("p", "Подальші дослідження доцільно спрямувати на заміну буфера в пам’яті довговічною чергою, кластеризацію "
          "брокера, підвищення ємності за рахунок пакетного запису, масштабування за довжиною черги брокера та "
          "проведення повторних прогонів на багатовузловому кластері для статистичної оцінки результатів."),
]

URL = "(дата звернення: 25.11.2026)"
SOURCES = [
    "Site Reliability Engineering: How Google Runs Production Systems / ed. by B. Beyer, C. Jones, J. Petoff, N. R. Murphy. Sebastopol : O’Reilly Media, 2016. 552 p.",
    "The Site Reliability Workbook: Practical Ways to Implement SRE / ed. by B. Beyer, N. R. Murphy, D. K. Rensin, K. Kawahara, S. Thorne. Sebastopol : O’Reilly Media, 2018. 508 p.",
    "Rosenthal C., Jones N. Chaos Engineering: System Resiliency in Practice. Sebastopol : O’Reilly Media, 2020. 290 p.",
    "Basiri A., Behnam N., de Rooij R., Hochstein L., Kosewski L., Reynolds J., Rosenthal C. Chaos Engineering. IEEE Software. 2016. Vol. 33, No. 3. P. 35–41.",
    "Al-Fuqaha A., Guizani M., Mohammadi M., Aledhari M., Ayyash M. Internet of Things: A Survey on Enabling Technologies, Protocols, and Applications. IEEE Communications Surveys & Tutorials. 2015. Vol. 17, No. 4. P. 2347–2376.",
    "MQTT Version 5.0 : OASIS Standard, 7 March 2019 / ed. by A. Banks, E. Briggs, K. Borgendale, R. Gupta. URL: https://docs.oasis-open.org/mqtt/mqtt/v5.0/mqtt-v5.0.html " + URL + ".",
    "Naik N. Choice of effective messaging protocols for IoT systems: MQTT, CoAP, AMQP and HTTP. 2017 IEEE International Systems Engineering Symposium (ISSE). Vienna, 2017. P. 1–7.",
    "Burns B., Grant B., Oppenheimer D., Brewer E., Wilkes J. Borg, Omega, and Kubernetes. Communications of the ACM. 2016. Vol. 59, No. 5. P. 50–57.",
    "Burns B., Beda J., Hightower K., Evenson L. Kubernetes: Up and Running. 3rd ed. Sebastopol : O’Reilly Media, 2022. 326 p.",
    "Huang P., Guo C., Zhou L., Lorch J. R., Dang Y., Chintalapati M., Yao R. Gray Failure: The Achilles’ Heel of Cloud-Scale Systems. Proceedings of the 16th Workshop on Hot Topics in Operating Systems (HotOS ’17). Whistler, 2017. P. 150–155.",
    "Kleppmann M. Designing Data-Intensive Applications. Sebastopol : O’Reilly Media, 2017. 616 p.",
    "Nygard M. T. Release It! Design and Deploy Production-Ready Software. 2nd ed. Raleigh : Pragmatic Bookshelf, 2018. 376 p.",
    "Newman S. Building Microservices: Designing Fine-Grained Systems. 2nd ed. Sebastopol : O’Reilly Media, 2021. 612 p.",
    "Sridharan C. Distributed Systems Observability. Sebastopol : O’Reilly Media, 2018. 36 p.",
    "Jamshidi P., Pahl C., Mendonça N. C., Lewis J., Tilkov S. Microservices: The Journey So Far and Challenges Ahead. IEEE Software. 2018. Vol. 35, No. 3. P. 24–35.",
    "Forsgren N., Humble J., Kim G. Accelerate: The Science of Lean Software and DevOps. Portland : IT Revolution Press, 2018. 288 p.",
    "ISO/IEC 25010:2011. Systems and software engineering – Systems and software Quality Requirements and Evaluation (SQuaRE) – System and software quality models. Geneva : ISO, 2011. 34 p.",
    "Prometheus Documentation. URL: https://prometheus.io/docs/ " + URL + ".",
    "KEDA Documentation: Prometheus scaler. URL: https://keda.sh/docs/latest/scalers/prometheus/ " + URL + ".",
    "Chaos Mesh Documentation. URL: https://chaos-mesh.org/docs/ " + URL + ".",
    "Argo CD – Declarative GitOps CD for Kubernetes. URL: https://argo-cd.readthedocs.io/ " + URL + ".",
    "EMQX Documentation: HTTP Authentication and Authorization, Shared Subscription. URL: https://docs.emqx.com/ " + URL + ".",
    "TimescaleDB Documentation: Hypertables. URL: https://docs.timescale.com/ " + URL + ".",
    "Wokwi Documentation: ESP32 Simulation. URL: https://docs.wokwi.com/ " + URL + ".",
    "OpenGitOps: GitOps Principles v1.0.0. URL: https://opengitops.dev/ " + URL + ".",
    "FastAPI Documentation. URL: https://fastapi.tiangolo.com/ " + URL + ".",
    "Telegram Bot API. URL: https://core.telegram.org/bots/api " + URL + ".",
    "Kubernetes Documentation: Configure Liveness, Readiness and Startup Probes. URL: https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/ " + URL + ".",
    "Dobbelaere P., Esmaili K. S. Kafka versus RabbitMQ: A comparative study of two industry reference publish/subscribe implementations. Proceedings of the 11th ACM International Conference on Distributed and Event-based Systems (DEBS ’17). Barcelona, 2017. P. 227–238.",
    "Gunawi H. S., Hao M., Suminto R. O., Laksono A., Satria A. D., Adityatama J., Eliazar K. J. Why Does the Cloud Stop Computing? Lessons from Hundreds of Service Outages. Proceedings of the Seventh ACM Symposium on Cloud Computing (SoCC ’16). Santa Clara, 2016. P. 1–16.",
    "Pelkonen T., Franklin S., Teller J., Cavallaro P., Huang Q., Meza J., Veeraraghavan K. Gorilla: A Fast, Scalable, In-Memory Time Series Database. Proceedings of the VLDB Endowment. 2015. Vol. 8, No. 12. P. 1816–1827.",
    "Grafana Documentation. URL: https://grafana.com/docs/grafana/latest/ " + URL + ".",
]

REFS = [("h1", "СПИСОК ВИКОРИСТАНИХ ДЖЕРЕЛ")] + [("p", f"{i + 1}. {s}") for i, s in enumerate(SOURCES)]


def read(rel, start=None, end=None):
    lines = open(f"{REPO}/{rel}", encoding="utf-8").read().split("\n")
    return "\n".join(lines[(start or 1) - 1:end])


def appendices():
    return [
        ("apptitle",),
        ("h1", "Додаток А\nКод модуля обробки телеметрії"),
        ("code", "Лістинг А.1 – Модуль services/ingestion-service/app/telemetry.py",
         read("services/ingestion-service/app/telemetry.py"), "А.1"),
        ("h1", "Додаток Б\nПравила запису SLI та алерти burn rate"),
        ("code", "Лістинг Б.1 – Фрагмент infra/monitoring/slo-rules.yaml",
         read("infra/monitoring/slo-rules.yaml", 1, 110), "Б.1"),
        ("h1", "Додаток В\nМаніфести сценаріїв Chaos Mesh"),
        ("code", "Лістинг В.1 – Сценарій ingestion-pod-kill",
         read("infra/chaos/experiments/ingestion-pod-kill.yaml"), "В.1"),
        ("code", "Лістинг В.2 – Сценарій db-network-delay",
         read("infra/chaos/experiments/db-network-delay.yaml"), "В.2"),
        ("code", "Лістинг В.3 – Сценарій ingestion-mqtt-partition",
         read("infra/chaos/experiments/ingestion-mqtt-partition.yaml"), "В.3"),
        ("h1", "Додаток Г\nІнструкція з розгортання системи"),
        ("p", "Вимоги: Docker (Linux або Docker Desktop на macOS/Windows з WSL2), kind, kubectl, python3 з пакетом "
              "pyyaml, вільні порти 80, 443, 1883, близько 8 ГБ ОЗП для Docker."),
        ("ol", ["клонувати репозиторій і перейти в його каталог;",
                "скопіювати збережений окремо файл .env з токенами й паролями (шаблон – .env.example);",
                "виконати ./scripts/bootstrap.sh (≈15 хв при першому запуску);",
                "додати до /etc/hosts рядок, який виводить скрипт, для доменів grafana.local, argocd.local, "
                "emqx.local, api.iot.local та інших;",
                "отримати адресу брокера для прошивки Wokwi командою ./scripts/ngrok-url.sh і зареєструвати "
                "пристрій у Telegram-боті;",
                "запуск експериментів: ./scripts/chaos_experiment.py <сценарій> --config full|baseline, "
                "./scripts/run_matrix.sh, ./scripts/load_test.py <профіль>."]),
        ("p", "Програмне забезпечення, розроблене в роботі, подається на кафедру окремим архівом [[2026 F2 магістр "
              "Федюра М.zip]] відповідно до вимог методичних вказівок."),
    ]
