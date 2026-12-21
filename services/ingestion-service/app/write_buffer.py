"""Telemetry writes with an in-memory buffer for database outages.

While the buffer is not empty (the database recently failed), new rows go
straight to the buffer instead of waiting on a dead database (circuit
breaker). A background thread writes the buffer in batches once the database
is back; those rows are counted as "success" then.
"""
import collections
import itertools
import logging
import threading

from app import config, db
from app.metrics import MESSAGES_PROCESSED, WRITE_BUFFER_SIZE

log = logging.getLogger(__name__)

INSERT_TELEMETRY = """
    INSERT INTO telemetry (time, device_id, temperature, humidity, cpu_load, motion_alert)
    VALUES (%s, %s, %s, %s, %s, %s)
"""

_buffer: collections.deque = collections.deque()
_lock = threading.Lock()


def size() -> int:
    return len(_buffer)


def clear():
    with _lock:
        _buffer.clear()
        WRITE_BUFFER_SIZE.set(0)


def insert_rows(rows):
    with db.cursor(commit=True) as cur:
        cur.executemany(INSERT_TELEMETRY, rows)


def store(row) -> str:
    """Write one row. Returns "success", "buffered" or "error" (buffer full)."""
    if not _buffer:
        try:
            insert_rows([row])
            return "success"
        except db.UNAVAILABLE_ERRORS as exc:
            log.warning("Database unavailable, buffering telemetry: %s", exc)
    with _lock:
        if len(_buffer) >= config.WRITE_BUFFER_MAX:
            return "error"
        _buffer.append(row)
        WRITE_BUFFER_SIZE.set(len(_buffer))
    return "buffered"


def flush() -> int:
    """Write buffered rows in batches until empty or the database fails again.
    Returns the number of rows written."""
    written = 0
    while True:
        with _lock:
            batch = list(itertools.islice(_buffer, config.WRITE_BATCH_SIZE))
        if not batch:
            return written
        try:
            insert_rows(batch)
        except db.UNAVAILABLE_ERRORS:
            return written
        with _lock:
            for _ in batch:
                _buffer.popleft()
            WRITE_BUFFER_SIZE.set(len(_buffer))
        MESSAGES_PROCESSED.labels(status="success").inc(len(batch))
        written += len(batch)


def run_flusher(stop: threading.Event):
    while not stop.wait(1):
        if _buffer:
            written = flush()
            if written:
                log.info("Flushed %s buffered telemetry rows (%s left)", written, len(_buffer))
