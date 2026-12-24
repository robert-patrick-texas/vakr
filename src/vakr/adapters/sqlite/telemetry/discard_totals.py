"""Dropped packets of a few interfaces over a ranking's window (E.57 #15, DASH-004).

The ranking of errors ranks by errors alone, from the projection (E.28). The
rows it shows then get their drops from here: one grouped read of each
table's primary-key ranges, for at most 100 interfaces. So the projection
needs no new form, and a ranking costs no more than the rows it shows.

Dependencies:
    sqlite3: Statements on the read transaction.
    vakr.adapters.sqlite.telemetry.*: Read helpers, keys, and the store.
    vakr.ports.telemetry.rankings: The bounds.

Safety:
    Bounded by the window (at most one day) and the number of interfaces.
    Table names come from the catalog; every value is a bound parameter.

Example:
    >>> discard_totals.__name__
    'discard_totals'
"""

# The statement interpolates checked partition names and placeholders only.
# ruff: noqa: S608

from collections.abc import Sequence

from vakr.adapters.sqlite.telemetry.discards import FAMILY, narrow_tables
from vakr.adapters.sqlite.telemetry.keys import find_key
from vakr.adapters.sqlite.telemetry.reads import native_start, sources
from vakr.adapters.sqlite.telemetry.store import SqliteTelemetryStore
from vakr.domain.ids import CollectorId, InterfaceId
from vakr.domain.quality import Quality
from vakr.domain.series import TimeWindow
from vakr.domain.timestamps import to_epoch_us
from vakr.ports.telemetry.rankings import DropTotals, check_discard_bounds

_LACKS = ", ".join(
    f"max(quality_flags & {int(flag)})"
    for flag in (Quality.IN_DISCARDS_UNSUPPORTED, Quality.OUT_DISCARDS_UNSUPPORTED)
)


def discard_totals(
    store: SqliteTelemetryStore, collector_id: CollectorId, window: TimeWindow,
    interfaces: Sequence[InterfaceId],
) -> dict[InterfaceId, DropTotals]:  # fmt: skip
    """Sum the drops of some interfaces over the window; see ``RankingQuery``.

    Args:
        store: The open store.
        collector_id: The one collector whose samples count.
        window: Bounded window, at most one day.
        interfaces: At most 100 interfaces.

    Returns:
        dict[InterfaceId, DropTotals]: The totals of each interface with a sample in a table
        that has the columns of drops.

    Raises:
        ValidationError: If the window or the number of interfaces is out of bounds.
        sqlite3.Error: If a query fails.
    """
    check_discard_bounds(window.duration.total_seconds(), len(interfaces))
    found: dict[int, DropTotals] = {}
    with store.reading() as conn:
        collector = find_key(conn, store.keys, "collector", collector_id)
        keys = {k: i for i in interfaces
                if (k := find_key(conn, store.keys, "interface", i)) is not None}  # fmt: skip
        start, end = native_start(conn, to_epoch_us(window.start)), to_epoch_us(window.end)
        if collector is None or not keys or start >= end:
            return {}
        narrow = narrow_tables(conn, FAMILY)
        marks = ", ".join("?" * len(keys))
        for name in sources(conn, FAMILY, start, end):
            if name in narrow:
                continue
            rows = conn.execute(
                f"SELECT series_key, sum(in_discard_delta), sum(out_discard_delta), {_LACKS} "
                f"FROM {name} WHERE series_key IN ({marks}) AND collector_key = ? "
                "AND ts_us >= ? AND ts_us < ? GROUP BY series_key",
                (*keys, collector, start, end),
            )
            for key, *row in rows:
                found[key] = _joined(found.get(key, DropTotals()), row)
    return {keys[key]: totals for key, totals in found.items()}


def _joined(held: DropTotals, row: Sequence[int | None]) -> DropTotals:
    """Add one table's sums to what the tables before it gave.

    Args:
        held: The totals so far.
        row: Inbound and outbound sums (``NULL`` for no difference), and the two flags.

    Returns:
        DropTotals: Both together; ``None`` only where neither has a count.

    Raises:
        None
    """
    counts = [
        old if new is None else (old or 0) + new
        for old, new in zip((held.in_discards, held.out_discards), row[:2], strict=True)
    ]
    lacks = (held.in_unsupported or bool(row[2]), held.out_unsupported or bool(row[3]))
    return DropTotals(*counts, *lacks)
