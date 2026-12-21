#!/usr/bin/env python3
"""Runs one load test and records the results.

    ./scripts/load_test.py --list
    ./scripts/load_test.py ramp                  # profile from load-tests/profiles.yaml
    ./scripts/load_test.py stress --config baseline

Results: results/<time>-load-<profile>-<config>/ and the Grafana dashboard
"IoT Experiments".
"""
import argparse
import json
import sys
import time

import yaml

from lab import ROOT, cluster, loadgen, log, measure, results

PROFILES = ROOT / "load-tests" / "profiles.yaml"


def parse_stages(stages: str) -> list[tuple[int, int]]:
    """"10:60,50:120" -> [(10, 60), (50, 120)] (devices, seconds)."""
    return [tuple(int(x) for x in stage.split(":")) for stage in stages.split(",")]


def run(args, profile: dict):
    stages, interval = profile["stages"], float(profile.get("interval", 1))
    peak_devices = max(devices for devices, _ in parse_stages(stages))

    cluster.set_config(args.config)
    run_id, run_dir = results.new_run(f"load-{args.profile}-{args.config}")
    prefix = results.device_prefix(run_id)

    log(f"load test {args.profile}: {stages} (a message every {interval:g}s per device)")
    t_start = loadgen.start(prefix, stages, interval)
    t_end, totals = loadgen.wait_end()
    cluster.assert_config(args.config)
    time.sleep(20)  # let Prometheus scrape the tail

    rows, stored = measure.collect(prefix, t_start, t_end, t_zero=t_start)
    results.write_timeseries(run_dir, rows)
    summary = {
        "run_id": run_id, "kind": "load", "scenario": f"load-{args.profile}",
        "profile_name": args.profile, "profile": stages, "interval": interval,
        "config": args.config, "version": cluster.image_version(), "valid": stored > 0,
        "devices": peak_devices, "msg_per_s_target": peak_devices / interval, "mttr_s": None,
        "t_start": t_start, "t_inject": t_start, "t_chaos_end": t_start, "t_end": t_end,
    }
    summary.update(measure.load_metrics(rows, t_start, t_end))
    sent = totals["sent"] + totals.get("failed", 0)
    summary.update(measure.delivery(sent, stored, measure.error_count(t_start, t_end)))
    summary["publish_failed_at_client"] = totals.get("failed", 0)
    summary["connect_failed"] = totals.get("connect_failed", 0)
    results.save(run_dir, summary)
    print(json.dumps({k: summary[k] for k in (
        "sent", "stored", "lost", "delivery_ratio", "max_throughput_msg_s",
        "p95_max_during_ms", "max_replicas", "pod_restarts")}, indent=2))


def main():
    profiles = yaml.safe_load(PROFILES.read_text())
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("profile", nargs="?", choices=sorted(profiles))
    parser.add_argument("--config", choices=["full", "baseline"], default="full")
    parser.add_argument("--list", action="store_true", help="show the profiles")
    args = parser.parse_args()
    if args.list or not args.profile:
        for name, profile in profiles.items():
            print(f"{name:8} {profile['stages']:45} {profile['title']}")
        return
    try:
        run(args, profiles[args.profile])
    finally:
        loadgen.cleanup_test_devices()
        if args.config != "full":
            cluster.set_config("full")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("interrupted - run ./scripts/chaos_experiment.py --restore")
