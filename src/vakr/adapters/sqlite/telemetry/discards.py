"""Dropped packets in the day partitions of interface samples (E.57 #7, schema 6).

Schema 6 adds six columns to the staging table ``obs_iface_hot``. The day
partitions take them from here, not from a new template, because a new
template is breaking (E.14 #3) and SQLite adds a nullable column without
touching a row. ``widen`` adds them to a partition in the transaction that
creates or next writes it, and marks it in the catalog. A partition from
before the update has no mark until then: it lacks the columns, and every
read selects ``NULL`` for them, so its drops are "not measured", never 0.

A release rolled back to an older schema creates partitions without the
mark; the next write of this release widens those too.

Dependencies:
    sqlite3: Statements on the caller's connection and transaction.
    vakr.adapters.sqlite.telemetry.layout: Column names and checked table names.

Safety:
    Table names pass ``layout.checked``; column names are constants.

Example:
    >>> metric_column(Metric.IN_DISCARDS, "obs_iface_d20261001", frozenset())
    'in_discard_rate'
    >>> metric_column(Metric.IN_DISCARDS, "obs_iface_d20261001", {"obs_iface_d20261001"})
    'NULL'
"""

import sqlite3
from collections.abc import Collection

from vakr.adapters.sqlite.telemetry.layout import DISCARD_COLUMNS, METRIC_COLUMN, checked
from vakr.domain.series import Metric

FAMILY = "obs_iface"
"""The one family whose day partitions are widened."""


def widen(conn: sqlite3.Connection, table: str) -> None:
    """Add the columns of dropped packets to a day partition that lacks them, and mark it.

    Args:
        conn: Connection holding the write lock.
        table: A catalogued day partition of ``obs_iface``.

    Returns:
        None

    Raises:
        StorageError: If ``table`` is not a partition name.
        sqlite3.Error: If a statement fails; the caller rolls everything back.
    """
    found = conn.execute(
        "SELECT 1 FROM partition_catalog WHERE table_name = ? AND has_discards = 1", (table,)
    )
    if found.fetchone() is not None:
        return
    for column in DISCARD_COLUMNS:
        kind = "REAL" if column.endswith("_rate") else "INTEGER"
        conn.execute(f"ALTER TABLE {checked(table)} ADD COLUMN {column} {kind}")
    conn.execute("UPDATE partition_catalog SET has_discards = 1 WHERE table_name = ?", (table,))


def narrow_tables(conn: sqlite3.Connection, family: str) -> frozenset[str]:
    """Name the day partitions of a family that lack the columns of dropped packets.

    Args:
        conn: Connection inside the caller's transaction.
        family: A native family; only ``obs_iface`` has such columns.

    Returns:
        frozenset[str]: Table names; empty for every other family.

    Raises:
        sqlite3.Error: If the catalog cannot be read.
    """
    if family != FAMILY:
        return frozenset()
    rows = conn.execute(
        "SELECT table_name FROM partition_catalog WHERE family = ? AND has_discards IS NULL",
        (family,),
    )
    return frozenset(str(r[0]) for r in rows)


def metric_column(metric: Metric, table: str, narrow: Collection[str]) -> str:
    """Return the column that holds a metric in one table, or ``NULL`` where it has none.

    Args:
        metric: The metric.
        table: Its family's staging table or a day partition.
        narrow: What ``narrow_tables`` returned in this transaction.

    Returns:
        str: The column name, or ``NULL``.

    Raises:
        None
    """
    column = METRIC_COLUMN[metric]
    return "NULL" if table in narrow and column in DISCARD_COLUMNS else column
