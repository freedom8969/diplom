#!/usr/bin/env python3
"""Mirrors every run of results/ into TimescaleDB for the Grafana dashboard
"IoT Experiments" (the runners publish new runs themselves; this is for a new
or recreated database - bootstrap.sh calls it).

    ./scripts/experiments_db.py
"""
from lab import db

if __name__ == "__main__":
    db.sync_all()
