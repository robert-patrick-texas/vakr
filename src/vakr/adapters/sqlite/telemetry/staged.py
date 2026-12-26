"""How a read of many series goes through staging: which rows, and the newest first (E.61 #25).

Staging holds up to 17 minutes of every series and is clustered on time. Only the samples of
interfaces have an index by series (E.69), so a read of many series makes one pass over all the
rows. What stands here keeps that pass short.

Dependencies:
    sqlite3: Statements on the caller's read transaction.
    vakr.adapters.sqlite.telemetry.layout: The names of the staging tables.

Safety:
    Read-only. SQL is made of fixed text and checked table names; values are bound by the caller.

Example:
    >>> marks([1, 2, 3]), only_these([7, 4])
    ('?, ?, ?', ('AND series_key IN (?, ?)', (4, 7)))
"""

# SQL text interpolates checked staging names only.
# ruff: noqa: S608

import sqlite3
from collections.abc import Collection, Iterator

from vakr.adapters.sqlite.telemetry.layout import hot_table

CHUNK = 500
"""Series per statement, within SQLite's compound-select limit."""
RECENT_US = 180_000_000
"""The part of staging that a read looks at first: three polls of 60 s (E.61 #25)."""


def marks(values: Collection[object]) -> str:
    """Return one placeholder for each value.

    Args:
        values: The values to bind.

    Returns:
        str: Such as ``"?, ?, ?"``.

    Raises:
        None
    """
    return ", ".join("?" * len(values))


def only_these(keys: Collection[int]) -> tuple[str, tuple[int, ...]]:
    """Return the condition that keeps a few series, or none for many.

    One pass over staging reads every row whatever is asked; this keeps it from sorting and
    returning the rows of others. The caller drops them when there is no condition.

    Args:
        keys: The series.

    Returns:
        tuple[str, tuple[int, ...]]: SQL that starts with ``AND``, or nothing, and its values.

    Raises:
        None
    """
    if len(keys) > CHUNK:
        return "", ()
    return f"AND series_key IN ({marks(keys)})", tuple(sorted(keys))


def spans(
    conn: sqlite3.Connection, family: str, bounds: tuple[int, int]
) -> Iterator[tuple[int, int]]:
    """Split a window of staging into its last minutes and the rest, the newest first.

    Staging holds up to 17 minutes. A port that is up has a row in the last few, so a page of
    such ports needs no more.

    Args:
        conn: Connection inside the read transaction.
        family: A native family that moves to day partitions.
        bounds: ``(start_us, end_us)``.

    Returns:
        Iterator[tuple[int, int]]: At most two spans, which hold every row of the window.

    Raises:
        sqlite3.Error: If a query fails.
    """
    start, end = bounds
    last = conn.execute(f"SELECT MAX(ts_us) FROM {hot_table(family)}").fetchone()[0]
    if last is not None:
        cut = max(start, min(end, last - RECENT_US))
        yield from ((cut, end), (start, cut))
