"""Summaries of a short window that SQLite works out itself, exactly (E.17 #13, E.28, E.65).

The full scan (``rankings.scan``) hands every sample to Python as text, because the
nearest-rank p95 needs them all. Below 20 samples the p95 is the largest one, and SQLite has
that at once: 15 minutes at a poll each minute, which is what the overview ranks. The packet
total is rounded to whole packets, so SQLite's sum decides it too, unless it lies so near to
a half that the last bits of the sum matter.

An interface with more samples, or with such a total, is named, and the caller takes it from
the full scan. So every summary is the one that the full scan gives.

Dependencies:
    sqlite3; vakr.logic.stats: When a p95 is the maximum.
    vakr.adapters.sqlite.telemetry.reads, layout: The tables of a window.

Safety:
    Read-only, inside the caller's read transaction; bounded by the window. SQL text
    interpolates fixed columns and checked table names only.

Example:
    >>> whole_packets(2_000_000.0), whole_packets(2_500_000.0) is None
    (2, True)
"""

# ruff: noqa: S608

import math
import sqlite3
from collections.abc import Collection
from typing import Any

from vakr.adapters.sqlite.telemetry.layout import hot_table
from vakr.adapters.sqlite.telemetry.ranking_parts import (
    BOTH,
    EVERY_INTERFACE,
    FAMILY,
    PACKETS,
    a_few,
)
from vakr.adapters.sqlite.telemetry.reads import sources
from vakr.logic.stats import p95_is_maximum

QUICK_SPAN_US = 15 * 60 * 1_000_000
"""Longest window worth a try: the default one (DASH-003)."""
_DOUBT = 1e-14
"""Far above the relative error of a sum of 20 values that are not negative, about 2e-15."""
_COLUMNS = (
    "series_key, count(*), count(in_bps), count(out_bps), max(in_bps), max(out_bps), "
    f"count(CASE WHEN {BOTH} THEN 1 END), "
    f"coalesce(sum(CASE WHEN {BOTH} THEN in_error_delta END), 0), "
    f"coalesce(sum(CASE WHEN {BOTH} THEN out_error_delta END), 0), "
    f"count(CASE WHEN {PACKETS} THEN 1 END), "
    f"total(CASE WHEN {PACKETS} THEN (in_pps + out_pps) * sample_elapsed_us END)"
)

type Figures = tuple[int, int, int, float | None, float | None, int, int, int, int | None]
"""``WindowSummary`` without its interface, in field order."""


def whole_packets(total: float) -> int | None:
    """Round a sum of packets times microseconds to whole packets, when its last bits don't matter.

    Args:
        total: The sum, as SQLite worked it out.

    Returns:
        int | None: The packets; ``None`` when the exact sum must decide.

    Raises:
        None
    """
    if not math.isfinite(total) or total < 0:
        return None
    packets = total / 1_000_000
    low, high = round(packets * (1 - _DOUBT)), round(packets * (1 + _DOUBT))
    return low if low == high else None


def _largest(a: Any, b: Any) -> Any:
    """Return the larger of two maxima, either of which may be missing.

    Args:
        a: One.
        b: The other.

    Returns:
        Any: The larger; ``None`` when both are missing.

    Raises:
        None
    """
    return b if a is None else a if b is None else max(a, b)


def _joined(a: tuple[Any, ...], b: tuple[Any, ...]) -> tuple[Any, ...]:
    """Join what two tables say of one interface.

    Args:
        a: A row of ``_COLUMNS`` without its key.
        b: The other.

    Returns:
        tuple[Any, ...]: The row over both.

    Raises:
        None
    """
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2], _largest(a[3], b[3]), _largest(a[4], b[4]),
            *(x + y for x, y in zip(a[5:], b[5:], strict=True)))  # fmt: skip


def quick_figures(
    conn: sqlite3.Connection, collector: int, bounds: tuple[int, int],
    only: Collection[int] | None = None,
) -> tuple[dict[int, Figures], set[int]]:  # fmt: skip
    """Summarise a short window, and name the interfaces that need the full scan.

    Args:
        conn: Connection inside the read transaction.
        collector: The collector's key.
        bounds: ``(start_us, end_us)``, clamped to the native horizon.
        only: Just these interface keys; ``None`` for every one.

    Returns:
        tuple[dict[int, Figures], set[int]]: The figures by interface key, and the keys of
        the interfaces whose figures are not certain, which the first part leaves out.

    Raises:
        sqlite3.Error: If a query fails.
    """
    rows: dict[int, tuple[Any, ...]] = {}
    named, those = a_few(only)
    # No index has this order, so SQLite finishes every sum before the first row. It does so
    # without Python's lock, and the rest of an overview goes on meanwhile (E.68 #1).
    for name in sources(conn, FAMILY, *bounds):
        keyed = named or ("" if name == hot_table(FAMILY) else EVERY_INTERFACE)
        for key, *rest in conn.execute(
            f"SELECT {_COLUMNS} FROM {name} WHERE {keyed}collector_key = ? AND ts_us >= ? "
            "AND ts_us < ? GROUP BY series_key ORDER BY +series_key", (*those, collector, *bounds),
        ):  # fmt: skip
            if only is not None and key not in only:
                continue
            row = tuple(rest)
            rows[key] = _joined(rows[key], row) if key in rows else row
    found: dict[int, Figures] = {}
    unsure: set[int] = set()
    for key, (n, ins, outs, top_in, top_out, counted, e_in, e_out, moved, total) in rows.items():
        exact = counted > 0 and moved == counted
        packets = whole_packets(total) if exact else None
        if (exact and packets is None) or not p95_is_maximum(max(ins, outs)):
            unsure.add(key)
        else:
            found[key] = (n, ins, outs, top_in, top_out, counted, e_in, e_out, packets)
    return found, unsure
