"""PostgreSQL / TimescaleDB: connection pool and schema."""
import logging
import threading
from contextlib import contextmanager

import psycopg2
from psycopg2.pool import ThreadedConnectionPool

from app import config

log = logging.getLogger(__name__)

# Errors meaning "the database is unreachable right now" (RuntimeError: no free
# pooled connection in time). They trigger the degraded mode, not a 5xx.
UNAVAILABLE_ERRORS = (psycopg2.OperationalError, psycopg2.InterfaceError, RuntimeError)

SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS devices (
        device_id VARCHAR(64) PRIMARY KEY,
        name VARCHAR(128) NOT NULL,
        type VARCHAR(32) NOT NULL,
        room VARCHAR(128),
        sunny_side BOOLEAN,
        target_temperature DOUBLE PRECISION NOT NULL DEFAULT 22.0,
        target_humidity DOUBLE PRECISION NOT NULL DEFAULT 50.0,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS telemetry (
        time TIMESTAMPTZ NOT NULL,
        device_id VARCHAR(64) NOT NULL,
        temperature DOUBLE PRECISION,
        humidity DOUBLE PRECISION,
        cpu_load DOUBLE PRECISION,
        motion_alert BOOLEAN NOT NULL DEFAULT FALSE
    )
    """,
    # Temperature norm (target +/- tolerance) of outdoor sensors; NULL = not set.
    "ALTER TABLE devices ADD COLUMN IF NOT EXISTS temperature_tolerance DOUBLE PRECISION",
    "CREATE EXTENSION IF NOT EXISTS timescaledb",
    "SELECT create_hypertable('telemetry', 'time', if_not_exists => TRUE)",
    # "latest reading of every device" (device list, bot) must not scan the chunk
    "CREATE INDEX IF NOT EXISTS telemetry_device_time_idx ON telemetry (device_id, time DESC)",
]


def _connect_kwargs():
    return dict(
        host=config.DB_HOST, port=config.DB_PORT, dbname=config.DB_NAME,
        user=config.DB_USER, password=config.DB_PASS,
        connect_timeout=config.DB_CONNECT_TIMEOUT,
        keepalives=1, keepalives_idle=5, keepalives_interval=2, keepalives_count=2,
        tcp_user_timeout=config.DB_TCP_USER_TIMEOUT_MS,
        options=f"-c statement_timeout={config.DB_STATEMENT_TIMEOUT_MS}",
    )


_pool = None
_pool_lock = threading.Lock()
# ThreadedConnectionPool raises when exhausted; the semaphore makes callers
# wait for a free connection instead.
_pool_slots = threading.BoundedSemaphore(config.DB_POOL_MAX)


def _get_pool() -> ThreadedConnectionPool:
    global _pool
    with _pool_lock:
        if _pool is None:
            _pool = ThreadedConnectionPool(1, config.DB_POOL_MAX, **_connect_kwargs())
    return _pool


@contextmanager
def cursor(commit=False):
    """Cursor on a pooled connection. Broken connections (e.g. after a database
    restart) are closed instead of being returned to the pool."""
    if not _pool_slots.acquire(timeout=config.DB_POOL_WAIT_SECONDS):
        raise RuntimeError("Timed out waiting for a database connection")
    try:
        pool = _get_pool()
        conn = pool.getconn()
        broken = False
        try:
            with conn.cursor() as cur:
                yield cur
            if commit:
                conn.commit()
            else:
                conn.rollback()  # end the implicit read transaction
        except (psycopg2.OperationalError, psycopg2.InterfaceError):
            broken = True
            raise
        except Exception:
            try:
                conn.rollback()
            except Exception:
                broken = True
            raise
        finally:
            pool.putconn(conn, close=broken or bool(conn.closed))
    finally:
        _pool_slots.release()


def ensure_schema():
    """Create tables, the hypertable and indexes (idempotent)."""
    conn = psycopg2.connect(**_connect_kwargs())
    try:
        with conn, conn.cursor() as cur:
            for statement in SCHEMA:
                cur.execute(statement)
    finally:
        conn.close()
