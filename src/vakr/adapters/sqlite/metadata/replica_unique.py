"""Unique names and codes while a peer copies the primary's rows (MPOS-003, E.41).

The rows are written one by one, and a unique index applies to each write. So
a name may be taken for a moment, or for good: two records exchanged it since
the last pull, or this node holds a record of its own with it. These functions
make room before the rows are written, inside the copy's transaction.

Dependencies:
    vakr.adapters.sqlite.metadata.transaction: The writing transaction.
    logging: A warning for each record that makes room.
    vakr.domain.regions: How names compare, and how long they may be.

Safety:
    SQL names come from ``replica_set``; values are bound.

Example:
    >>> aside("lab", bytes(range(16)))
    'lab-0a0b0c0d0e0f'
"""

import logging
from collections.abc import Iterable, Sequence

from vakr.adapters.sqlite.metadata.transaction import SqliteTransaction
from vakr.domain.regions import MAX_NAME_LENGTH, fold_case

_LOG = logging.getLogger(__name__)


def park_changed(tx: SqliteTransaction, table: str, cols: tuple[str, ...],
                 unique: tuple[tuple[str, ...], tuple[str, ...]],
                 rows: Iterable[tuple[object, ...]]) -> None:  # fmt: skip
    """Give each row whose unique key is about to change a name that no other row can have.

    The rows are written one by one, and a unique index applies to each write.
    So two records that exchanged a name or a code since the last pull would
    stop the copy at the first of them (E.41).

    Args:
        tx: The writing transaction.
        table: A replicated table with an ``id``.
        cols: Its columns.
        unique: Its entry in ``replica_set.UNIQUE_TEXTS``.
        rows: The snapshot's decoded rows, which are written next.

    Returns:
        None

    Raises:
        StorageError: If a read or write fails.
    """
    scope, texts = unique
    compared = (*scope, *texts)
    at, key_at = [cols.index(c) for c in compared], cols.index("id")
    found = tx.query(f"SELECT id, {', '.join(compared)} FROM {table}")  # noqa: S608
    local = {r["id"]: tuple(r[c] for c in compared) for r in found}
    sets = ", ".join(f"{c} = '~' || hex(id)" for c in texts)
    sql = f"UPDATE {table} SET {sets} WHERE id = ?"  # noqa: S608  # allowlisted names
    for row in rows:
        key = row[key_at]
        if key in local and local[key] != tuple(row[i] for i in at):
            tx.execute(sql, (key,))


def rehome_sites(tx: SqliteTransaction) -> None:
    """Take a site of the peer's own out of a region that the copy removed (MPOS-003).

    The primary's sites have their region again by now. A site that only this
    node holds would point at nothing, and the copy would fail when it commits,
    at every pull. It stays, in no region. Its ID joins its name if another
    site there has that name.

    Args:
        tx: The writing transaction, after the sites were written.

    Returns:
        None

    Raises:
        StorageError: If a read or write fails.
    """
    for row in tx.query("SELECT id, name FROM site WHERE region_id IS NOT NULL "
                        "AND region_id NOT IN (SELECT id FROM region)"):  # fmt: skip
        taken = tx.query("SELECT 1 FROM site WHERE region_id IS NULL AND name = ?", (row["name"],))
        name = aside(row["name"], row["id"]) if taken else row["name"]
        if taken:
            _LOG.warning("site of this node's own gives way to the primary's: name %r is now %r",
                         row["name"], name)  # fmt: skip
        tx.execute("UPDATE site SET region_id = NULL, name = ? WHERE id = ?", (name, row["id"]))


def aside(name: str, key: bytes) -> str:
    """Return a name that no other record has, for a site that only this node holds.

    Args:
        name: The record's name.
        key: Its ID.

    Returns:
        str: The name and the end of the ID, at most as long as such a name may be.

    Raises:
        None
    """
    return f"{name[: MAX_NAME_LENGTH - 13]}-{key[-6:].hex()}"


def log_removed(tx: SqliteTransaction, gone: Sequence[tuple[object, ...]]) -> None:
    """Log the regions that the copy removes, because the primary lacks them (MPOS-003).

    Args:
        tx: The writing transaction, before they go.
        gone: Their keys.

    Returns:
        None

    Raises:
        StorageError: If the read fails.
    """
    for key in gone:
        for row in tx.query("SELECT name FROM region WHERE id = ?", key):
            _LOG.warning("region of this node's own is not on the primary: %r is removed",
                         row["name"])  # fmt: skip


def make_way(tx: SqliteTransaction, table: str, cols: tuple[str, ...],
             unique: tuple[tuple[str, ...], tuple[str, ...]],
             rows: Sequence[tuple[object, ...]]) -> None:  # fmt: skip
    """Give up each name or code of the peer's own sites that the primary has.

    A peer may hold a site that the primary lacks, and the migration gave both
    nodes unique codes and names in regions. The primary's site keeps its name
    on both nodes; the peer's own gets another one, or no code, and the log says
    so. Otherwise the copy would fail at every pull (MPOS-003). No other kind of
    record gives way: an account or a device of the peer's own stops the copy,
    so that a person decides.

    Args:
        tx: The writing transaction.
        table: A replicated table with an ``id``.
        cols: Its columns.
        unique: Its entry in ``replica_set.UNIQUE_TEXTS``.
        rows: The snapshot's decoded rows, which are written next.

    Returns:
        None

    Raises:
        StorageError: If a read or write fails.
    """
    scope, texts = unique
    ids = {row[cols.index("id")] for row in rows}
    found = tx.query(f"SELECT id, {', '.join((*scope, *texts))} FROM {table}")  # noqa: S608
    own = [r for r in found if r["id"] not in ids]
    for text in texts if own else ():
        within = scope if text == "name" else ()
        at = [cols.index(c) for c in (*within, text)]
        taken = {_key([row[i] for i in at]) for row in rows}
        for r in own:
            if r[text] is not None and _key([r[c] for c in (*within, text)]) in taken:
                value = None if text == "code" else aside(r[text], r["id"])
                _LOG.warning("%s of this node's own gives way to the primary's: %s %r is now %s",
                             table, text, r[text], repr(value) if value else "no code")  # fmt: skip
                tx.execute(f"UPDATE {table} SET {text} = ? WHERE id = ?", (value, r["id"]))  # noqa: S608


def _key(values: Sequence[object]) -> tuple[object, ...]:
    """Return a unique key in a form that meets every index: texts without regard to case.

    An index that regards case is stricter than this; then a name makes way
    that could have stayed, and nothing fails.

    Args:
        values: The columns of the key.

    Returns:
        tuple[object, ...]: The key.

    Raises:
        None
    """
    return tuple(fold_case(v) if isinstance(v, str) else v for v in values)
