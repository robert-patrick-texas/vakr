"""Reads of many series in one statement, for the pages that show many subjects (E.56).

A page of 500 ports needs one fact of each. Staging is clustered on time, so
it is scanned once for all of them; a day partition is clustered on the
series, so each series costs one seek there. Partitions are asked newest
first, and only for the series that are still without an answer: a port that
carried traffic a minute ago costs no look at yesterday.

Dependencies:
    sqlite3: Statements on the caller's read transaction.
    vakr.adapters.sqlite.telemetry.*: Keys, layout, and the partition catalog.

Safety:
    Read-only. Table names come from the catalog via ``layout.checked``, conditions are
    fixed text of this package, and every value is a bound parameter.

Example:
    >>> newest_rows.__name__, newest_values.__name__
    ('newest_rows', 'newest_values')
"""

# SQL text interpolates checked partition names and this package's fixed conditions only.
# ruff: noqa: S608

import itertools
import sqlite3
from collections.abc import Collection, Iterator, Mapping, Sequence
from typing import Any
from uuid import UUID

from vakr.adapters.sqlite.telemetry.discards import narrow_tables
from vakr.adapters.sqlite.telemetry.keys import DICTIONARIES, KeyCache
from vakr.adapters.sqlite.telemetry.layout import hot_table, select_list
from vakr.adapters.sqlite.telemetry.partitions import BOUNDARY, state, tables
from vakr.adapters.sqlite.telemetry.reads import SUBJECT_DICTIONARY, native_start, sources
from vakr.adapters.sqlite.telemetry.staged import CHUNK, marks, only_these, spans

_FAR_FUTURE = 1 << 62


def keys_of(
    conn: sqlite3.Connection, cache: KeyCache, family: str, subjects: Sequence[UUID]
) -> dict[int, Any]:
    """Return the series key of each subject that has telemetry, the unknown ones in one read.

    Args:
        conn: Connection inside the read transaction.
        cache: The key cache.
        family: The subjects' native family.
        subjects: Interfaces or devices.

    Returns:
        dict[int, Any]: Series key to subject.

    Raises:
        sqlite3.Error: If the dictionary cannot be read.
    """
    dictionary = SUBJECT_DICTIONARY[family]
    table, key_column, uuid_column = DICTIONARIES[dictionary]
    wanted = {s: cache.key(dictionary, s) for s in subjects}
    # A port that was never polled has no key to remember, so each read asks for it again.
    unknown = {s.bytes: s for s, key in wanted.items() if key is None}
    for part in itertools.batched(unknown, CHUNK, strict=False):
        for blob, key in conn.execute(f"SELECT {uuid_column}, {key_column} FROM {table} "
                                      f"WHERE {uuid_column} IN ({marks(part)})", part):  # fmt: skip
            subject = unknown[blob]
            wanted[subject] = key
            cache.remember(dictionary, subject, key)
    return {key: subject for subject, key in wanted.items() if key is not None}


def rows_of(
    conn: sqlite3.Connection, family: str, keys: Collection[int], collector: int,
    bounds: tuple[int, int], query: tuple[str, str, str],
) -> Iterator[tuple[Any, ...]]:  # fmt: skip
    """Yield the rows of many series, table by table, the oldest table first.

    Args:
        conn: Connection inside the read transaction.
        family: A native family.
        keys: The series.
        collector: The collector key.
        bounds: ``(start_us, end_us)``.
        query: The select list, a condition, and what follows the ``WHERE`` clause.

    Returns:
        Iterator[tuple[Any, ...]]: The rows (SQLite values).

    Raises:
        sqlite3.Error: If a query fails.
    """
    columns, condition, tail = query
    for table in sources(conn, family, *bounds):
        for chunk in itertools.batched(sorted(keys), CHUNK, strict=False):
            sql = (f"SELECT {columns} FROM {table} WHERE series_key IN ({marks(chunk)}) "
                   "AND collector_key = ? AND ts_us >= ? AND ts_us < ? "
                   f"AND {condition} {tail}")  # fmt: skip
            yield from conn.execute(sql, (*chunk, collector, *bounds))


def newest_values(
    conn: sqlite3.Connection, family: str, keys: Collection[int], collectors: Sequence[int],
    bounds: tuple[int, int], condition: str, column: str = "ts_us",
) -> dict[int, int]:  # fmt: skip
    """Return one column of each series' newest row that meets a condition: its time by default.

    Args:
        conn: Connection inside the read transaction.
        family: A native family that moves to day partitions.
        keys: The series.
        collectors: The collector keys. With several, the newest row of any of them counts, and
            only its time can be asked for.
        bounds: ``(start_us, end_us)``.
        condition: Fixed SQL over the family's columns.
        column: A whole-number column that is never ``NULL``.

    Returns:
        dict[int, int]: Series key to the value; a series without such a row is left out.

    Raises:
        sqlite3.Error: If a query fails.
    """
    wanted, (few, those) = set(keys), only_these(keys)
    found: dict[int, int] = {}
    for span in spans(conn, family, bounds):
        if wanted <= found.keys():
            return found
        # Beside MAX, SQLite takes a plain column from the row that holds the maximum.
        staged = conn.execute(
            f"SELECT series_key, {column}, MAX(ts_us) FROM {hot_table(family)} "
            f"WHERE collector_key IN ({marks(collectors)}) AND ts_us >= ? AND ts_us < ? "
            f"AND {condition} {few} GROUP BY series_key",
            (*collectors, *span, *those),
        )
        found = {int(k): int(value) for k, value, _ in staged if k in wanted} | found
    for table in reversed(tables(conn, family, *bounds)):  # each row here is older than staging
        here: dict[int, int] = {}
        for chunk, collector in itertools.product(
            list(itertools.batched(sorted(wanted - found.keys()), CHUNK, strict=False)), collectors
        ):
            sql = (f"WITH c(k) AS (VALUES {', '.join(['(?)'] * len(chunk))}) SELECT k, "
                   f"(SELECT {column} FROM {table} WHERE series_key = c.k AND collector_key = ? "
                   f"AND ts_us >= ? AND ts_us < ? AND {condition} "
                   "ORDER BY ts_us DESC LIMIT 1) FROM c")  # fmt: skip
            for k, value in conn.execute(sql, (*chunk, collector, *bounds)):
                if value is not None:
                    here[int(k)] = max(int(value), here.get(int(k), int(value)))
        found |= here
    return found


def newest_rows(
    conn: sqlite3.Connection, family: str, keys: Collection[int], collector: int, condition: str,
    columns: str = "",
) -> dict[int, tuple[Any, ...]]:  # fmt: skip
    """Return the newest retained row of each series that meets a condition (DB-005).

    Of two rows with one time, the larger observation UUID is the newest.

    Args:
        conn: Connection inside the read transaction.
        family: A native family that moves to day partitions.
        keys: The series.
        collector: The collector key.
        condition: Fixed SQL over the family's columns.
        columns: What to select, the series key first: columns that every table of the family has.
            Empty for the full row.

    Returns:
        dict[int, tuple[Any, ...]]: Series key to its row; a series without one is left out.

    Raises:
        sqlite3.Error: If a query fails.
    """
    since, hot, wanted = native_start(conn, 0), hot_table(family), set(keys)
    where = f"collector_key = ? AND ts_us >= ? AND {condition}"
    newest = "ORDER BY ts_us DESC, observation_uuid DESC"
    few, those = only_these(wanted)
    found: dict[int, tuple[Any, ...]] = {}
    for start, end in spans(conn, family, (since, _FAR_FUTURE)):
        if wanted <= found.keys():
            return found
        # One pass finds the newest time of each series, and then one seek its row.
        staged = conn.execute(
            f"SELECT {columns or select_list(family, hot, ())} "
            "FROM (SELECT series_key AS k, MAX(ts_us) AS t "
            f"FROM {hot} WHERE {where} AND ts_us < ? {few} GROUP BY series_key) CROSS JOIN {hot} "
            f"WHERE ts_us = t AND series_key = k AND {where} ORDER BY observation_uuid",
            (collector, start, end, *those, collector, start),
        )
        found = {row[0]: row for row in staged if row[0] in wanted} | found
    narrow = narrow_tables(conn, family)
    for table in reversed(tables(conn, family, since, _FAR_FUTURE)):
        for chunk in itertools.batched(sorted(wanted - found.keys()), CHUNK, strict=False):
            sql = (f"WITH c(k) AS (VALUES {', '.join(['(?)'] * len(chunk))}) "
                   f"SELECT {columns or select_list(family, table, narrow)} "
                   f"FROM c CROSS JOIN {table} "
                   "WHERE series_key = c.k AND collector_key = ? "
                   "AND (ts_us, observation_uuid) = (SELECT ts_us, observation_uuid "
                   f"FROM {table} WHERE series_key = c.k AND {where} "
                   f"{newest} LIMIT 1)")  # fmt: skip
            rows = conn.execute(sql, (*chunk, collector, collector, since))
            found.update({row[0]: row for row in rows})
    return found


def last_rows(
    conn: sqlite3.Connection, family: str, since: Mapping[int, int], collector: int,
    query: tuple[str, str], most: int,
) -> dict[int, list[tuple[Any, ...]]]:  # fmt: skip
    """Return the last few rows of each series that meet a condition, the newest first.

    Args:
        conn: Connection inside the read transaction.
        family: A native family that moves to day partitions.
        since: Each series with the time from which its rows count, in epoch microseconds.
        collector: The collector key.
        query: The select list, after the series key and the time, and a condition.
        most: Most rows of a series.

    Returns:
        dict[int, list[tuple[Any, ...]]]: Series key to its rows; one without a row is left out.

    Raises:
        sqlite3.Error: If a query fails.
    """
    found: dict[int, list[tuple[Any, ...]]] = {}
    if not since:
        return found
    first = native_start(conn, min(since.values()))
    columns = f"series_key, ts_us, {query[0]}"
    where = f"collector_key = ? AND ts_us >= ? AND {query[1]}"
    newest = "ORDER BY ts_us DESC, observation_uuid DESC"
    left = dict(since)
    walk = conn.execute(f"SELECT {columns} FROM {hot_table(family)} WHERE {where} {newest}",
                        (collector, first))  # fmt: skip
    for row in walk:
        if row[1] >= left.get(row[0], _FAR_FUTURE):
            rows = found.setdefault(row[0], [])
            rows.append(row)
            if len(rows) == most:
                del left[row[0]]
                if not left:
                    break
    walk.close()
    boundary = state(conn, BOUNDARY) or 0  # a series that asks for staged rows alone is done
    left = {key: max(at, first) for key, at in left.items() if at < boundary}
    for table in reversed(tables(conn, family, first, _FAR_FUTURE)) if left else ():
        for key, at in list(left.items()):
            rows = found.setdefault(key, [])
            rows += conn.execute(
                f"SELECT {columns} FROM {table} WHERE series_key = ? AND {where} {newest} LIMIT ?",
                (key, collector, at, most - len(rows)),
            )
            if len(rows) == most:
                del left[key]
    return {key: rows for key, rows in found.items() if rows}
