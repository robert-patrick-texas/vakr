"""The staging mover and WAL checkpoint: ``maintain(now)`` (ADR-021, E.21).

Staging turns each 10-second commit into appends at the right edge of a
small, time-ordered table instead of one page write per series. Every 15
minutes the service loop calls ``maintain(now)``, which moves every staged
row older than ``now - 2 min`` in steps of at most 5 minutes of results, so
that a batch of new results does not wait for all of it (E.69 #9). Each step
is **one** transaction: it copies the rows into their day partitions in key
order, deletes them from staging, and advances the boundary. A row is
therefore in staging exactly when its timestamp is at or after the boundary,
in every snapshot a reader can see (STATE-001): readers never see a row twice
or miss one, and a crash at any point leaves the state after a whole step.

After the last step, ``PRAGMA wal_checkpoint(TRUNCATE)`` resets the WAL. Under
continuous reads the passive autocheckpoints cannot, and the benchmark's
WAL grew to 1.19 GB without this step.

Dependencies:
    vakr.adapters.sqlite.telemetry.*: Layout, catalog, the store, and tuning.
    vakr.domain: Timestamps and errors.

Safety:
    The boundary only moves forward, so a clock that steps back moves
    nothing. Table names come from ``layout``.

Example:
    >>> MaintenanceReport.__dataclass_fields__.keys() >= {"moved", "boundary"}
    True
"""

# Mover statements interpolate checked partition and staging names only.
# ruff: noqa: S608

import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime

from vakr.adapters.sqlite.encoding import decode_time, encode_time
from vakr.adapters.sqlite.telemetry.layout import (
    DAY_US,
    KEY_COLUMNS,
    MOVED_FAMILIES,
    all_columns,
    day_start,
    hot_table,
)
from vakr.adapters.sqlite.telemetry.partitions import BOUNDARY, ensure_day, set_state, state
from vakr.adapters.sqlite.telemetry.port_newest import following
from vakr.adapters.sqlite.telemetry.store import SqliteTelemetryStore
from vakr.adapters.sqlite.telemetry.tuning import MOVE_LAG, MOVE_STEP
from vakr.domain.timestamps import require_utc

_STEP_US = int(MOVE_STEP.total_seconds()) * 1_000_000
_PAUSE_S = 0.01
"""Between two steps: a batch that waits for the write lock needs a moment to take it."""


@dataclass(frozen=True, slots=True)
class MaintenanceReport:
    """What one ``maintain`` call did.

    Attributes:
        boundary: The staging boundary afterwards (UTC).
        moved: Rows moved from staging into day partitions.
        checkpoint_busy: The truncating checkpoint could not finish because
            a reader held an old snapshot; the next call retries.
        wal_frames: WAL frames the checkpoint found.
    """

    boundary: datetime
    moved: int
    checkpoint_busy: bool
    wal_frames: int


def maintain(store: SqliteTelemetryStore, now: datetime) -> MaintenanceReport:
    """Move staged rows older than ``now - MOVE_LAG``, then truncate the WAL.

    Args:
        store: The open store.
        now: Reference time (UTC).

    Returns:
        MaintenanceReport: Rows moved, the boundary, and the checkpoint result.

    Raises:
        ValidationError: If ``now`` is not UTC.
        StorageError: If the database is unavailable; the steps before that stay done.
    """
    require_utc(now, "now")
    target = encode_time(now - MOVE_LAG)
    boundary, moved = _step(store, target)
    while boundary < target:
        time.sleep(_PAUSE_S)
        boundary, more = _step(store, target)
        moved += more
    busy, frames, _done = store.checkpoint()
    return MaintenanceReport(decode_time(boundary), moved, bool(busy), frames)


def _step(store: SqliteTelemetryStore, target: int) -> tuple[int, int]:
    """Move the oldest staged rows, at most ``MOVE_STEP`` of them by time, in one transaction.

    A step starts at the oldest row, so time without any costs no step.

    Args:
        store: The open store.
        target: Where the boundary goes in the end, microseconds.

    Returns:
        tuple[int, int]: The boundary afterwards, and the rows moved.

    Raises:
        StorageError: If the database is unavailable; nothing moved.
    """
    with store.writing() as conn, following(conn):
        boundary = state(conn, BOUNDARY) or 0
        if boundary >= target:
            return boundary, 0
        oldest = [conn.execute(f"SELECT min(ts_us) FROM {hot_table(family)} WHERE ts_us < ?",
                               (target,)).fetchone()[0] for family in MOVED_FAMILIES]  # fmt: skip
        first = min((ts for ts in oldest if ts is not None), default=target)
        boundary = min(first + _STEP_US, target)
        moved = sum(_move(conn, family, boundary) for family in MOVED_FAMILIES)
        set_state(conn, BOUNDARY, boundary)
        return boundary, moved


def _move(conn: sqlite3.Connection, family: str, target: int) -> int:
    """Move one family's staged rows older than ``target`` into day partitions.

    Args:
        conn: Connection holding the write lock.
        family: A native family.
        target: The new boundary, microseconds.

    Returns:
        int: Rows moved.

    Raises:
        sqlite3.Error: If a statement fails; the caller rolls back.
    """
    hot = hot_table(family)
    columns = ", ".join(all_columns(family))
    order = ", ".join(KEY_COLUMNS)
    moved = 0
    first = conn.execute(f"SELECT min(ts_us) FROM {hot} WHERE ts_us < ?", (target,)).fetchone()[0]
    while first is not None:
        day = day_start(first)
        end = min(day + DAY_US, target)
        table = ensure_day(conn, family, day)
        moved += conn.execute(
            f"INSERT OR IGNORE INTO {table} ({columns}) SELECT {columns} FROM {hot} "
            f"WHERE ts_us >= ? AND ts_us < ? ORDER BY {order}",
            (first, end),
        ).rowcount
        first = conn.execute(
            f"SELECT min(ts_us) FROM {hot} WHERE ts_us >= ? AND ts_us < ?", (end, target)
        ).fetchone()[0]
    conn.execute(f"DELETE FROM {hot} WHERE ts_us < ?", (target,))
    return moved
