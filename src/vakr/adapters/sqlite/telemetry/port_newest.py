"""One small row for each port and collector: its newest sample and its last traffic (E.69).

A list of the whole network needs the newest sample of every port. A port that is down has none
in staging, so a read asked every day table for it. ``port_newest`` says where the newest sample
is, what its two rates are, and when the port last carried traffic: a read takes one row.

``note`` writes the rows in the transaction that stores the samples (``writer``). ``rebuild`` makes
all of them again from the samples; the collector calls it at each start. ``port_newest_reads``
reads them.

**The marks.** An older release writes samples and not the rows. ``port_newest_mark`` holds what
the store looked like after the last write that kept the rows right: the staging boundary, the
last number of the replication log, and the cursor of each partner with the time when it was set:
a cursor can go back and reach the same number again. Every write of samples and every move
changes one of them, in any release. With other marks nobody reads or writes the
rows until the next ``rebuild``, and the reads look through the samples (``many``).

Dependencies:
    sqlite3: Statements on the caller's transaction.
    vakr.adapters.sqlite.telemetry.*: Layout, the store, and the reads of the samples.

Safety:
    The rows are derived from the samples, so without them a read is slower and never wrong. SQL
    is fixed text of this module; every value is a bound parameter.

Example:
    >>> note.__name__, rebuild.__name__
    ('note', 'rebuild')
"""

# SQL text interpolates this module's fixed text only.
# ruff: noqa: S608

import sqlite3
from collections.abc import Generator, Iterable
from contextlib import contextmanager
from typing import Any

from vakr.adapters.sqlite.telemetry.discards import FAMILY
from vakr.adapters.sqlite.telemetry.latest import EVIDENCE
from vakr.adapters.sqlite.telemetry.layout import all_columns
from vakr.adapters.sqlite.telemetry.many import newest_rows, newest_values
from vakr.adapters.sqlite.telemetry.partitions import BOUNDARY
from vakr.adapters.sqlite.telemetry.reads import NOT_ATTEMPTED_BIT, native_start
from vakr.adapters.sqlite.telemetry.store import SqliteTelemetryStore

type Row = tuple[Any, ...]

TRAFFIC = f"{EVIDENCE} AND (in_bps > 0 OR out_bps > 0)"
"""A sample with traffic; a poll that was not made says nothing of it."""
FAR_FUTURE = 1 << 62
"""Later than any sample, in epoch microseconds."""
_IN, _OUT, _FLAGS = map(all_columns(FAMILY).index, ("in_bps", "out_bps", "quality_flags"))
_STORE = (
    f"SELECT name, value FROM telemetry_state WHERE name = '{BOUNDARY}' "
    "UNION ALL SELECT name, seq FROM sqlite_sequence WHERE name = 'repl_log' "
    "UNION ALL SELECT 'repl_cursor ' || hex(source_collector), last_seq FROM repl_cursor "
    "UNION ALL SELECT 'repl_cursor_at ' || hex(source_collector), updated_us FROM repl_cursor"
)
"""What each write of samples and each move changes; ``sqlite_sequence`` outlives a purge."""
_INSERT = (
    "INSERT INTO port_newest (collector_key, series_key, ts_us, observation_uuid, in_bps, "
    "out_bps, traffic_us) VALUES (?, ?, ?, ?, ?, ?, ?)"
)
_NEWER = "(excluded.ts_us, excluded.observation_uuid) > (ts_us, observation_uuid)"
_NOTE = (
    f"{_INSERT} ON CONFLICT (collector_key, series_key) DO UPDATE SET "
    + "".join(f"{c} = CASE WHEN {_NEWER} THEN excluded.{c} ELSE {c} END, "
              for c in ("ts_us", "observation_uuid", "in_bps", "out_bps"))
    + "traffic_us = max(coalesce(traffic_us, excluded.traffic_us), "
    "coalesce(excluded.traffic_us, traffic_us))"
)  # fmt: skip
"""Of two samples with one time the larger UUID is the newest (DB-005); traffic counts apart."""


def marks_right(conn: sqlite3.Connection) -> bool:
    """Tell whether the rows know every sample of the store.

    Args:
        conn: Connection inside the caller's transaction.

    Returns:
        bool: False before the first build, and after a write of an older release.

    Raises:
        sqlite3.Error: If a table cannot be read.
    """
    held = conn.execute("SELECT name, value FROM port_newest_mark").fetchall()
    return dict(held) == dict(conn.execute(_STORE).fetchall())


def _mark(conn: sqlite3.Connection) -> None:
    """Say that the rows know every sample of the store as it is now.

    Args:
        conn: Connection holding the write lock.

    Returns:
        None

    Raises:
        sqlite3.Error: If a statement fails; the caller rolls back.
    """
    conn.execute("DELETE FROM port_newest_mark")
    conn.execute(f"INSERT INTO port_newest_mark (name, value) {_STORE}")


@contextmanager
def following(conn: sqlite3.Connection) -> Generator[None]:
    """Let the marks follow what the block changes, if they are right before it.

    Every transaction that stores samples, moves them, or sets a cursor runs in this block.

    Args:
        conn: Connection holding the write lock, before the first change.

    Returns:
        Generator[None]: A context manager; a block that raises leaves the marks alone.

    Raises:
        sqlite3.Error: If a statement fails; the caller rolls back.
    """
    were_right = marks_right(conn)
    yield
    if were_right:
        _mark(conn)


def note(conn: sqlite3.Connection, samples: Iterable[Row]) -> None:
    """Write the rows of ports that got samples; without right marks, do nothing.

    Call it inside ``following``, before the log and the cursors change. A sample that was
    stored before has the values of its first copy, so it changes nothing.

    Args:
        conn: Connection holding the write lock.
        samples: Full ``obs_iface`` rows, in any order.

    Returns:
        None

    Raises:
        sqlite3.Error: If a statement fails; the caller rolls back.
    """
    if not marks_right(conn):
        return
    rows = []
    for row in samples:
        if row[_FLAGS] & NOT_ATTEMPTED_BIT:
            continue
        (series, collector, ts, uuid), rates = row[:4], (row[_IN], row[_OUT])
        carried = ts if any((rate or 0) > 0 for rate in rates) else None
        rows.append((collector, series, ts, uuid, *rates, carried))
    conn.executemany(_NOTE, sorted(rows, key=lambda r: r[:4]))


def rebuild(store: SqliteTelemetryStore) -> int:
    """Make every row again from the samples, in one transaction.

    Args:
        store: The open store.

    Returns:
        int: Rows written: one for each port and collector with a sample.

    Raises:
        StorageError: If the database is unavailable; the rows and the marks stay as they were.
    """
    written = 0
    with store.writing() as conn:
        conn.execute("DELETE FROM port_newest")
        ports = [int(r[0]) for r in conn.execute("SELECT interface_key FROM dict_interface")]
        bounds = (native_start(conn, 0), FAR_FUTURE)
        columns = "series_key, ts_us, observation_uuid, in_bps, out_bps"
        for (collector,) in conn.execute("SELECT collector_key FROM dict_collector").fetchall():
            rows = newest_rows(conn, FAMILY, ports, collector, EVIDENCE, columns)
            traffic = newest_values(conn, FAMILY, rows.keys(), [collector], bounds, TRAFFIC)
            conn.executemany(_INSERT, ((collector, *rows[k], traffic.get(k)) for k in sorted(rows)))
            written += len(rows)
        _mark(conn)
    return written
