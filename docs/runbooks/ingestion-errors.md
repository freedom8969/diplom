# Runbook: помилки обробки телеметрії (IoTAvailabilitySloFastBurn / SlowBurn)

## Симптоми
- Алерт burn rate, на дашборді росте `iot_messages_processed_total{status="error"}`.
- Нові дані не з'являються в боті / Grafana.

## Діагностика
```bash
kubectl get pods -n iot-infra
kubectl logs -n iot-infra deploy/ingestion-service --tail=100 | grep -E "ERROR|Traceback"
kubectl exec -n iot-infra timescaledb-0 -- pg_isready -U postgres
```
1. `Database unavailable` / `OperationalError` у логах → проблема з БД (крок 1).
2. `Timed out waiting for a database connection` → пул вичерпано: БД повільна
   або навантаження перевищує можливості (крок 2).
3. Інші трейсбеки → баг у коді (крок 3).

## Відновлення
1. **БД:** `kubectl describe pod timescaledb-0 -n iot-infra` (OOMKilled? PVC?).
   Під перезапуститься автоматично за liveness-пробою; сервіс сам відновить
   з'єднання (биті з'єднання видаляються з пулу).
2. **Навантаження:** перевірити кількість реплік (`kubectl get hpa -n iot-infra`),
   KEDA має додати репліки; за потреби збільшити `DB_POOL_MAX` або ресурси БД.
3. **Баг:** відкотити останній коміт у git — ArgoCD синхронізує попередню версію.

## Після інциденту
Записати час виявлення / відновлення (MTTD / MTTR) і витрачений error budget.
