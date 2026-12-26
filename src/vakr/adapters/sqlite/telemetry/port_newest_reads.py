"""The reads of ``port_newest``: one row for each port, and not 30 day tables (E.69).

Each read asks in its own transaction whether the marks are right (``port_newest``). When they are
not, or a sample is not where its row says, it looks through the samples as before (``many``).
Both ways give the same answer.

Dependencies:
    sqlite3: Statements on the caller's read transaction.
    vakr.adapters.sqlite.telemetry.port_newest, many: The marks, and the reads of the samples.

Safety:
    Read-only. Table names come from ``layout`` and the catalog; every value is a bound parameter.

Example:
    >>> newest_samples.__name__, newest_rates.__name__, last_traffic.__name__
    ('newest_samples', 'newest_rates', 'last_traffic')
"""

# SQL text interpolates checked table names and fixed column lists only.
# ruff: noqa: S608

import itertools
import sqlite3
from collections import defaultdict
from collections.abc import Collection, Iterable, Iterator, Sequence

from vakr.adapters.sqlite.telemetry.discards import FAMILY, narrow_tables
from vakr.adapters.sqlite.telemetry.latest import EVIDENCE
from vakr.adapters.sqlite.telemetry.layout import day_table, hot_table, select_list
from vakr.adapters.sqlite.telemetry.many import CHUNK, marks, newest_rows, newest_values
from vakr.adapters.sqlite.telemetry.partitions import BOUNDARY, state, tables
from vakr.adapters.sqlite.telemetry.port_newest import FAR_FUTURE, TRAFFIC, Row, marks_right
from vakr.adapters.sqlite.telemetry.reads import native_start
from vakr.adapters.sqlite.telemetry.staged import only_these


def _kept(
    conn: sqlite3.Connection, columns: str, ports: Collection[int], collector: int
) -> Iterator[Row]:
    """Read the rows of some ports whose newest sample is not older than the native horizon.

    Args:
        conn: Connection inside the read transaction.
        columns: Columns of ``port_newest``.
        ports: The interface keys.
        collector: The collector key.

    Returns:
        Iterator[Row]: The interface key and the columns, for each port with a row.

    Raises:
        sqlite3.Error: If the query fails.
    """
    wanted, (few, those) = set(ports), only_these(ports)
    rows = conn.execute(
        f"SELECT series_key, {columns} FROM port_newest WHERE collector_key = ? AND ts_us >= ? "
        f"{few}", (collector, native_start(conn, 0), *those),
    )  # fmt: skip
    return (row for row in rows if row[0] in wanted)


def newest_rates(
    conn: sqlite3.Connection, ports: Collection[int], collector: int
) -> dict[int, Row]:
    """Return the two rates of the newest sample of each port that has one.

    Args:
        conn: Connection inside the read transaction.
        ports: The interface keys.
        collector: The collector key.

    Returns:
        dict[int, Row]: Interface key to itself and the rates, ``None`` for one that is missing.

    Raises:
        sqlite3.Error: If a query fails.
    """
    if marks_right(conn):
        return {row[0]: row for row in _kept(conn, "in_bps, out_bps", ports, collector)}
    columns = "series_key, in_bps, out_bps"
    return newest_rows(conn, FAMILY, ports, collector, EVIDENCE, columns)


def newest_samples(
    conn: sqlite3.Connection, ports: Collection[int], collector: int
) -> dict[int, Row]:
    """Return the whole newest sample of each port that has one, with one seek for each.

    Args:
        conn: Connection inside the read transaction.
        ports: The interface keys.
        collector: The collector key.

    Returns:
        dict[int, Row]: Interface key to its full ``obs_iface`` row.

    Raises:
        sqlite3.Error: If a query fails.
    """
    if marks_right(conn):
        places = list(_kept(conn, "ts_us, observation_uuid", ports, collector))
        found = _seek(conn, places, collector)
        if len(found) == len(places):
            return found
    return newest_rows(conn, FAMILY, ports, collector, EVIDENCE)


def _seek(conn: sqlite3.Connection, places: Iterable[Row], collector: int) -> dict[int, Row]:
    """Read samples by their full key.

    Args:
        conn: Connection inside the read transaction.
        places: The interface key, the time and the UUID of each sample.
        collector: The collector key.

    Returns:
        dict[int, Row]: Interface key to the full row; one that is not there is left out.

    Raises:
        sqlite3.Error: If a query fails.
    """
    hot, boundary = hot_table(FAMILY), state(conn, BOUNDARY) or 0
    by_table: dict[str, list[Row]] = defaultdict(list)
    for place in places:
        by_table[hot if place[1] >= boundary else day_table(FAMILY, place[1])].append(place)
    known = {hot, *tables(conn, FAMILY, native_start(conn, 0), FAR_FUTURE)}
    narrow = narrow_tables(conn, FAMILY)
    found: dict[int, Row] = {}
    for table in by_table.keys() & known:
        for chunk in itertools.batched(sorted(by_table[table]), CHUNK, strict=False):
            sql = (f"WITH c(k, t, u) AS (VALUES {', '.join(['(?, ?, ?)'] * len(chunk))}) "
                   f"SELECT {select_list(FAMILY, table, narrow)} FROM c CROSS JOIN {table} "
                   "WHERE series_key = c.k AND collector_key = ? AND ts_us = c.t "
                   "AND observation_uuid = c.u")  # fmt: skip
            rows = conn.execute(sql, (*itertools.chain.from_iterable(chunk), collector))
            found.update({row[0]: row for row in rows})
    return found


def last_traffic(
    conn: sqlite3.Connection, ports: Collection[int], collectors: Sequence[int],
    bounds: tuple[int, int],
) -> dict[int, int]:  # fmt: skip
    """Return when each port last carried traffic, as any of the collectors saw it.

    A row holds the last time alone. Where that is after the window, as with a clock that was
    wrong, the samples say what came before.

    Args:
        conn: Connection inside the read transaction.
        ports: The interface keys.
        collectors: The collector keys.
        bounds: ``(start_us, end_us)``, not before the native horizon.

    Returns:
        dict[int, int]: Interface key to epoch microseconds; a port without traffic is left out.

    Raises:
        sqlite3.Error: If a query fails.
    """
    if not marks_right(conn):
        return newest_values(conn, FAMILY, ports, collectors, bounds, TRAFFIC)
    wanted, (few, those) = set(ports), only_these(ports)
    rows = conn.execute(
        "SELECT series_key, MAX(traffic_us) FROM port_newest "
        f"WHERE collector_key IN ({marks(collectors)}) AND traffic_us >= ? {few} "
        "GROUP BY series_key", (*collectors, bounds[0], *those),
    )  # fmt: skip
    found = {int(k): int(at) for k, at in rows if k in wanted}
    late = [k for k, at in found.items() if at >= bounds[1]]
    if late:
        found = {k: at for k, at in found.items() if at < bounds[1]}
        found |= newest_values(conn, FAMILY, late, collectors, bounds, TRAFFIC)
    return found
