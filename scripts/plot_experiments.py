#!/usr/bin/env python3
"""Plots for the thesis from results/ produced by chaos_experiment.py.

    ./scripts/plot_experiments.sh          # runs this file in Docker with matplotlib

For every run:  results/<run>/timeline.png  (throughput, p95, replicas; chaos window shaded)
Comparison:     results/comparison.png      (full vs baseline per scenario, latest run of each)
                results/comparison.md       (the same numbers as a Markdown table)
"""
import csv
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

RESULTS = Path(__file__).resolve().parent.parent / "results"
COLORS = {"full": "#2a9d8f", "baseline": "#e76f51"}
plt.rcParams.update({"font.size": 10, "axes.grid": True, "grid.alpha": 0.3})


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def timeline(run_dir):
    summary = json.loads((run_dir / "summary.json").read_text())
    rows = list(csv.DictReader(open(run_dir / "timeseries.csv")))
    t = [int(r["t_rel"]) for r in rows]
    chaos_end = summary["t_chaos_end"] - summary["t_inject"]

    fig, axes = plt.subplots(3, 1, figsize=(9, 7.5), sharex=True)
    ax = axes[0]
    ax.plot(t, [num(r["stored_per_s"]) for r in rows], label="записано в БД, повід./с", color="#264653")
    ax.plot(t, [num(r["error_rate"]) or 0 for r in rows], label="помилки обробки, повід./с", color="#e63946")
    ax.set_ylabel("повід./с")
    ax.legend(loc="lower left")
    axes[1].plot(t, [(num(r["p95_latency_s"]) or float("nan")) * 1000 for r in rows], color="#f4a261")
    axes[1].axhline(200, ls="--", color="grey", lw=1)
    axes[1].set_ylabel("p95, мс")
    axes[1].set_yscale("log")
    axes[2].step(t, [num(r["replicas_ready"]) for r in rows], where="post", label="готові репліки")
    axes[2].step(t, [num(r["mqtt_connected"]) for r in rows], where="post", label="підключені до MQTT", ls="--")
    axes[2].set_ylabel("репліки")
    axes[2].legend(loc="upper left")
    axes[2].set_xlabel("час відносно введення збою, с")
    load = summary.get("kind") == "load"
    for a in axes:
        if not load:
            a.axvspan(0, max(chaos_end, 5), color="#e63946", alpha=0.12)
            a.axvline(0, color="#e63946", lw=1)
    if load:
        axes[2].set_xlabel("час від старту тесту, с")
    mttr = summary["mttr_s"]
    if load:
        title = (f"навантаження {summary['profile']}: макс. потік "
                 f"{summary.get('max_throughput_msg_s')} повід./с")
    else:
        title = (f"{summary['scenario']} ({summary['config']}): MTTR = "
                 f"{'—' if mttr is None else f'{mttr:.0f} с'}")
    fig.suptitle(f"{title}, доставлено {100 * summary['delivery_ratio']:.2f}%, "
                 f"втрачено {summary['lost']}")
    fig.tight_layout()
    fig.savefig(run_dir / "timeline.png", dpi=150)
    plt.close(fig)


def comparison():
    path = RESULTS / "summary.csv"
    if not path.exists():
        return
    latest = {}
    rows = [r for r in csv.DictReader(open(path))
            if r.get("valid") != "False" and r.get("kind", "chaos") in ("chaos", "")]
    newest = max((r.get("version", "") for r in rows), default="")
    for r in rows:
        if r.get("version", "") == newest:  # compare one software version only
            latest[(r["scenario"], r["config"])] = r  # later rows win
    scenarios = sorted({s for s, _ in latest})
    configs = [c for c in ("baseline", "full") if any(k[1] == c for k in latest)]
    metrics = [("mttr_s", "MTTR, с"), ("lost", "втрачено повідомлень"),
               ("p95_max_during_ms", "макс. p95 під час збою, мс"),
               ("weekly_budget_used_pct", "витрачено тижневого error budget, %")]

    fig, axes = plt.subplots(len(metrics), 1, figsize=(10, 3 * len(metrics)))
    width = 0.8 / max(1, len(configs))
    for ax, (key, label) in zip(axes, metrics):
        for i, c in enumerate(configs):
            vals = [num(latest.get((s, c), {}).get(key)) or 0 for s in scenarios]
            xs = [x + i * width for x in range(len(scenarios))]
            bars = ax.bar(xs, vals, width, label=c, color=COLORS[c])
            ax.bar_label(bars, fmt="%.4g", fontsize=8)
        ax.set_title(label)
        ax.set_xticks([x + width * (len(configs) - 1) / 2 for x in range(len(scenarios))])
        ax.set_xticklabels(scenarios, rotation=10)
        ax.legend()
    fig.tight_layout()
    fig.savefig(RESULTS / "comparison.png", dpi=150)
    plt.close(fig)

    cols = ["mttr_s", "delivery_ratio", "lost", "processing_errors", "p95_before_ms",
            "p95_max_during_ms", "max_replicas", "pod_restarts", "budget_burn_rate",
            "weekly_budget_used_pct"]
    lines = ["| Сценарій | Конфігурація | " + " | ".join(cols) + " |",
             "| --- | --- | " + " | ".join("---" for _ in cols) + " |"]
    for s in scenarios:
        for c in configs:
            r = latest.get((s, c))
            if r:
                lines.append(f"| {s} | {c} | " + " | ".join(r.get(k, "") or "—" for k in cols) + " |")
    (RESULTS / "comparison.md").write_text("\n".join(lines) + "\n")


def main():
    for run_dir in sorted(p for p in RESULTS.iterdir() if (p / "summary.json").exists()):
        timeline(run_dir)
        print("plotted", run_dir.name)
    comparison()
    print("comparison:", RESULTS / "comparison.png")


if __name__ == "__main__":
    main()
