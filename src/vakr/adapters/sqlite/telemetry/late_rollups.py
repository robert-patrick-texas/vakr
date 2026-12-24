"""Quarter-hours that got results after they were due: ``rollup_late``, schema 7 (E.60 #24).

The rollup job goes forward from one frontier, so a result that comes after it, such
as one of the other position after a break of the link, would never be counted. A
quarter-hour is rolled up 10 minutes after its end at the earliest (E.10). So each
write marks the quarter-hours of the results that it stores later than that, in its
own transaction. The job rolls them up again and forgets the mark, unless another
write came in between: ``writes`` then differs.

Dependencies:
    sqlite3: Statements on the caller's connection and transaction.
    vakr.domain.rollups: The width, and when a quarter-hour is complete.

Safety:
    One row for each quarter-hour of the native window at most, 2,880 for 30 days: a mark
    behind the native horizon is removed with the next one that is done.

Example:
    >>> sorted(ROLLED)
    ['obs_icmp', 'obs_iface', 'obs_poll']
"""

import sqlite3
import time
from collections.abc import Iterable
from datetime import timedelta

from vakr.adapters.sqlite.encoding import decode_time, encode_time
from vakr.adapters.sqlite.telemetry.partitions import HORIZON, state
from vakr.adapters.sqlite.telemetry.reads import native_start
from vakr.domain.rollups import ROLLUP_BUCKET_SECONDS, ROLLUP_SETTLE
from vakr.domain.series import TimeWindow
from vakr.ports.telemetry.results import LateBucket

ROLLED = frozenset({"obs_icmp", "obs_iface", "obs_poll"})
"""Families that a rollup rests on: a poll record gives the samples that were expected."""
_BUCKET_US = ROLLUP_BUCKET_SECONDS * 1_000_000
_SETTLE_US = ROLLUP_SETTLE // timedelta(microseconds=1)


def mark_late(conn: sqlite3.Connection, rows: Iterable[tuple[str, int]]) -> None:
    """Mark the quarter-hours of results that are stored late (writer hook).

    Args:
        conn: Connection holding the write lock, inside the batch transaction.
        rows: The family and the time of each row that the batch stores.

    Returns:
        None

    Raises:
        sqlite3.Error: If the statement fails; the caller rolls back.
    """
    due = time.time_ns() // 1_000 - _SETTLE_US
    late = {ts - ts % _BUCKET_US for family, ts in rows if family in ROLLED and ts < due}
    conn.executemany("INSERT INTO rollup_late (bucket_us, writes) VALUES (?, 1) "
                     "ON CONFLICT (bucket_us) DO UPDATE SET writes = writes + 1",
                     [(at,) for at in sorted(late)])  # fmt: skip


def late_buckets(
    conn: sqlite3.Connection, window: TimeWindow, limit: int
) -> tuple[LateBucket, ...]:
    """Read the marked quarter-hours that start in a window, oldest first.

    Args:
        conn: Connection inside a read transaction.
        window: The window.
        limit: Most of them.

    Returns:
        tuple[LateBucket, ...]: Without those behind the native horizon, whose single results
        are partly gone.

    Raises:
        sqlite3.Error: If the query fails.
    """
    rows = conn.execute(
        "SELECT bucket_us, writes FROM rollup_late WHERE bucket_us >= ? AND bucket_us < ? "
        "ORDER BY bucket_us LIMIT ?",
        (native_start(conn, encode_time(window.start)), encode_time(window.end), max(limit, 0)),
    )
    return tuple(LateBucket(decode_time(at), writes) for at, writes in rows)


def forget_late(conn: sqlite3.Connection, bucket: LateBucket) -> None:
    """Remove a mark if no write came since it was read, and the marks that expired.

    Args:
        conn: Connection holding the write lock.
        bucket: The mark as it was read.

    Returns:
        None

    Raises:
        sqlite3.Error: If a statement fails; the caller rolls back.
    """
    conn.execute("DELETE FROM rollup_late WHERE bucket_us = ? AND writes = ?",
                 (encode_time(bucket.start), bucket.writes))  # fmt: skip
    conn.execute("DELETE FROM rollup_late WHERE bucket_us < ?", (state(conn, HORIZON) or 0,))
