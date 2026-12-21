"""The two configurations compared in the experiments.

    full      the state from git: probes, KEDA (1-5 replicas), 2 mqtt-auth
              replicas, ArgoCD self-heal
    baseline  "without SRE practices": no probes, 1 replica of ingestion-service
              and mqtt-auth, KEDA paused, ArgoCD reconciliation paused
"""
import json
import time

from lab import DEPLOY, NS, kubectl, kubectl_json, log

AUTH = "mqtt-auth"
SCALER = "ingestion-service-scaler"
ARGO_APP = "iot-infrastructure"


def image_version() -> str:
    """Tag of the running ingestion-service image, e.g. "v11"."""
    spec = kubectl_json("get", "deploy", DEPLOY, "-n", NS)
    return spec["spec"]["template"]["spec"]["containers"][0]["image"].rsplit(":", 1)[-1]


def _has_probes() -> bool:
    spec = kubectl_json("get", "deploy", DEPLOY, "-n", NS)
    return "readinessProbe" in spec["spec"]["template"]["spec"]["containers"][0]


def assert_config(mode: str):
    """Abort the run if something (e.g. ArgoCD) changed the configuration."""
    if _has_probes() != (mode == "full"):
        raise RuntimeError(f"configuration drifted during the run (expected {mode})")


def _wait_argo_idle(timeout=300):
    """A sync still running from the previous run could re-apply the probes
    after the baseline patch."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        phase = kubectl("get", "application", ARGO_APP, "-n", "argocd",
                        "-o", "jsonpath={.status.operationState.phase}", check=False).strip()
        if phase not in ("Running", "Terminating"):
            return
        time.sleep(3)
    raise RuntimeError("ArgoCD sync still running after 5 minutes")


def _set_baseline():
    log("config=baseline: ArgoCD reconcile paused, KEDA paused at 1 replica, probes removed")
    # skip-reconcile rather than disabling auto-sync: the Application is managed
    # by the "root" app, whose self-heal would revert a syncPolicy change.
    kubectl("annotate", "application", ARGO_APP, "-n", "argocd",
            "argocd.argoproj.io/skip-reconcile=true", "--overwrite")
    _wait_argo_idle()
    kubectl("annotate", "scaledobject", SCALER, "-n", NS,
            "autoscaling.keda.sh/paused-replicas=1", "--overwrite")
    for name in (DEPLOY, AUTH):
        no_probes = {"spec": {"template": {"spec": {"containers": [{
            "name": name, "livenessProbe": None, "readinessProbe": None, "startupProbe": None}]}}}}
        kubectl("patch", "deploy", name, "-n", NS, "--type", "strategic", "-p", json.dumps(no_probes))
        kubectl("scale", "deploy", name, "-n", NS, "--replicas=1")


def _set_full():
    log("config=full: restoring the git state (ArgoCD self-heal, KEDA active)")
    kubectl("annotate", "scaledobject", SCALER, "-n", NS,
            "autoscaling.keda.sh/paused-replicas-", check=False)
    kubectl("annotate", "application", ARGO_APP, "-n", "argocd",
            "argocd.argoproj.io/skip-reconcile-", check=False)
    kubectl("annotate", "application", ARGO_APP, "-n", "argocd",
            "argocd.argoproj.io/refresh=hard", "--overwrite")
    for _ in range(60):
        if _has_probes():
            break
        time.sleep(5)
    else:
        raise RuntimeError("ArgoCD did not restore the probes within 5 minutes")
    _wait_argo_idle()


def set_config(mode: str):
    if mode == "baseline":
        _set_baseline()
    else:
        _set_full()
    for name in (DEPLOY, AUTH):
        kubectl("rollout", "status", f"deploy/{name}", "-n", NS, "--timeout=300s")
    time.sleep(10)
    assert_config(mode)  # still as requested after things settled
