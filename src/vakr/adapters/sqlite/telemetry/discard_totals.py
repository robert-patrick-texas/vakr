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
from vakr.domain.series import TimeWindow
from vakr.domain.timestamps import to_epoch_us
from vakr.ports.telemetry.rankings import check_discard_bounds


def discard_totals(
    store: SqliteTelemetryStore, collector_id: CollectorId, window: TimeWindow,
    interfaces: Sequence[InterfaceId],
) -> dict[InterfaceId, tuple[int, int]]:  # fmt: skip
    """Sum the drops of some interfaces over the window; see ``RankingQuery``.

    Args:
        store: The open store.
        collector_id: The one collector whose samples count.
        window: Bounded window, at most one day.
        interfaces: At most 100 interfaces.

    Returns:
        dict[InterfaceId, tuple[int, int]]: ``(inbound, outbound)`` drops of each interface
        with a counted sample.

    Raises:
        ValidationError: If the window or the number of interfaces is out of bounds.
        sqlite3.Error: If a query fails.
    """
    check_discard_bounds(window.duration.total_seconds(), len(interfaces))
    found: dict[int, tuple[int, int]] = {}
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
                f"SELECT series_key, sum(in_discard_delta), sum(out_discard_delta) FROM {name} "
                f"WHERE series_key IN ({marks}) AND collector_key = ? AND ts_us >= ? AND ts_us < ? "
                "AND in_discard_delta IS NOT NULL AND out_discard_delta IS NOT NULL "
                "GROUP BY series_key", (*keys, collector, start, end),
            )  # fmt: skip
            for key, inbound, outbound in rows:
                held = found.get(key, (0, 0))
                found[key] = (held[0] + inbound, held[1] + outbound)
    return {keys[key]: totals for key, totals in found.items()}
