#!/usr/bin/env python3
"""Runs one chaos experiment under constant load and records the results.

    ./scripts/chaos_experiment.py ingestion-pod-kill --config full
    ./scripts/chaos_experiment.py db-pod-failure --config baseline --devices 30
    ./scripts/chaos_experiment.py --restore      # back to the git state
    ./scripts/chaos_experiment.py --reanalyze    # recompute metrics of all runs

Scenarios: infra/chaos/experiments/<name>.yaml. Configurations: lab/cluster.py.

    |-- warmup --|-- fault (its duration) --|-- observe --|

Results: results/<time>-<scenario>-<config>/ and the Grafana dashboard
"IoT Experiments". Methodology: docs/chaos-experiments.md.
"""
import argparse
import json
import sys
import time

import yaml

from lab import ROOT, cluster, db, kubectl, loadgen, log, measure, results

EXPERIMENTS = ROOT / "infra" / "chaos" / "experiments"


def fault_seconds(chaos: dict) -> int:
    """Duration of the fault; pod-kill experiments have none (instant)."""
    duration = chaos["spec"].get("duration")
    return int(duration.rstrip("s")) if duration else 0


def run(args):
    chaos_file = EXPERIMENTS / f"{args.scenario}.yaml"
    chaos_s = fault_seconds(yaml.safe_load(chaos_file.read_text()))
    total = args.warmup + chaos_s + args.observe

    cluster.set_config(args.config)
    run_id, run_dir = results.new_run(f"{args.scenario}-{args.config}")
    prefix = results.device_prefix(run_id)

    log(f"load: {args.devices} devices x {1 / args.interval:.1f} msg/s for {total}s")
    t_start = loadgen.start(prefix, f"{args.devices}:{total}", args.interval)
    time.sleep(max(0, t_start + args.warmup - time.time()))

    cluster.assert_config(args.config)
    log(f"fault: {args.scenario}")
    t_inject = time.time()
    kubectl("apply", "-f", str(chaos_file))
    time.sleep(chaos_s or 10)
    kubectl("delete", "-f", str(chaos_file), "--ignore-not-found")
    t_chaos_end = time.time()
    log(f"fault removed, observing {args.observe}s")

    t_end, totals = loadgen.wait_end()
    cluster.assert_config(args.config)
    time.sleep(20)  # let Prometheus scrape the tail

    rows, stored = measure.collect(prefix, t_start, t_end, t_zero=t_inject)
    results.write_timeseries(run_dir, rows)
    summary = {
        "run_id": run_id, "kind": "chaos", "scenario": args.scenario, "config": args.config,
        "version": cluster.image_version(),
        "devices": args.devices, "msg_per_s_target": args.devices / args.interval,
        "warmup_s": args.warmup, "chaos_s": chaos_s, "observe_s": args.observe,
        "t_start": t_start, "t_inject": t_inject, "t_chaos_end": t_chaos_end, "t_end": t_end,
    }
    summary.update(measure.chaos_metrics(rows, summary))
    # paho resends QoS 1 messages queued while disconnected, so failed
    # publishes count as sent too
    sent = totals["sent"] + totals.get("failed", 0)
    summary.update(measure.delivery(sent, stored, measure.error_count(t_start, t_end),
                                    summary["throughput_before_msg_s"]))
    summary["publish_failed_at_client"] = totals.get("failed", 0)
    summary["alerts_first_firing_s"] = measure.alerts_fired_after(t_inject, t_start, t_end)
    if not summary["valid"]:
        log("!!! INVALID RUN: the system did not deliver the load before the fault")
    results.save(run_dir, summary)
    print(json.dumps({k: summary[k] for k in (
        "sent", "stored", "lost", "delivery_ratio", "mttr_s", "p95_before_ms",
        "p95_max_during_ms", "max_replicas", "weekly_budget_used_pct", "alerts_first_firing_s")},
        indent=2, ensure_ascii=False))


def reanalyze():
    """Recompute the metrics of finished chaos runs from their saved rows
    (e.g. after changing the MTTR definition) and resync the database."""
    for run_dir, summary in results.summaries():
        if summary.get("kind", "chaos") != "chaos":
            continue
        summary.update(measure.chaos_metrics(results.read_timeseries(run_dir), summary))
        results.write_summary(run_dir, summary)
        print(f"{run_dir.name:55} mttr={summary['mttr_s']}")
    results.rebuild_summary_csv()
    db.sync_all()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("scenario", nargs="?", help="file name in infra/chaos/experiments without .yaml")
    parser.add_argument("--config", choices=["full", "baseline"], default="full")
    parser.add_argument("--devices", type=int, default=30)
    parser.add_argument("--interval", type=float, default=1.0, help="seconds between messages of a device")
    parser.add_argument("--warmup", type=int, default=120)
    parser.add_argument("--observe", type=int, default=180)
    parser.add_argument("--restore", action="store_true", help="only restore the full configuration")
    parser.add_argument("--reanalyze", action="store_true", help="recompute metrics of finished runs")
    args = parser.parse_args()

    if args.reanalyze:
        reanalyze()
    elif args.restore:
        cluster.set_config("full")
        loadgen.cleanup_test_devices()
    elif not args.scenario:
        parser.error("scenario is required (or --restore / --reanalyze)")
    else:
        try:
            run(args)
        finally:
            loadgen.cleanup_test_devices()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("interrupted - run with --restore to bring the cluster back to the git state")
