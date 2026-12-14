"""Unique names and codes while a peer copies the primary's rows (MPOS-003, E.41).

The rows are written one by one, and a unique index applies to each write. So
a name may be taken for a moment, or for good: two records exchanged it since
the last pull, or this node holds a record of its own with it. These functions
make room before the rows are written, inside the copy's transaction.

Dependencies:
    vakr.adapters.sqlite.metadata.transaction: The writing transaction.
    vakr.adapters.sqlite.metadata.replica_rows, replica_set: One row's write, the unique keys.
    vakr.domain.regions: How names compare, and how long they may be.

Safety:
    SQL names come from ``replica_set``; values are bound. What changed is
    returned and not logged: the copy may still be rolled back.

Example:
    >>> aside("lab", bytes(range(16)))
    'lab-0a0b0c0d0e0f'
"""

from collections.abc import Iterable, Sequence

from vakr.adapters.sqlite.metadata.replica_rows import key_text, write_row
from vakr.adapters.sqlite.metadata.replica_set import UNIQUE_TEXTS
from vakr.adapters.sqlite.metadata.transaction import SqliteTransaction
from vakr.domain.errors import DuplicateError
from vakr.domain.regions import MAX_NAME_LENGTH, fold_case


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


def park_hids(tx: SqliteTransaction, table: str, cols: tuple[str, ...],
              rows: Sequence[tuple[object, ...]]) -> None:  # fmt: skip
    """Take a key in hirdir off each row that is about to lose it (META-016, E.43).

    The key is unique among the records in use. When a device is replaced, or
    one ends and another takes its key, the primary's rows move the key, and the
    first row written could meet the old holder. A record that only this node
    holds gives its key up too: the primary says whose it is.

    Args:
        tx: The writing transaction.
        table: ``region``, ``site`` or ``device``; any other table has no such key.
        cols: Its columns.
        rows: The snapshot's decoded rows, which are written next.

    Returns:
        None

    Raises:
        StorageError: If a read or write fails.
    """
    if "hid" not in cols:
        return
    state = "admin_state" if table == "device" else "retired"
    key_at, hid_at, state_at = (cols.index(c) for c in ("id", "hid", state))
    said = {row[key_at]: (row[hid_at], row[state_at]) for row in rows}
    taken = {hid for hid, _ in said.values()}
    found = tx.query(f"SELECT id, hid, {state} AS state FROM {table} WHERE hid IS NOT NULL")  # noqa: S608
    for r in found:
        if r["hid"] in taken and said.get(r["id"]) != (r["hid"], r["state"]):
            tx.execute(f"UPDATE {table} SET hid = NULL WHERE id = ?", (r["id"],))  # noqa: S608


def rehome_sites(tx: SqliteTransaction) -> list[str]:
    """Take a site of the peer's own out of a region that the copy removed (MPOS-003).

    The primary's sites have their region again by now. A site that only this
    node holds would point at nothing, and the copy would fail when it commits,
    at every pull. It stays, in no region. Its ID joins its name if another
    site there has that name.

    Args:
        tx: The writing transaction, after the sites were written.

    Returns:
        list[str]: One line for each site that got another name, for the log.

    Raises:
        StorageError: If a read or write fails.
    """
    notes = []
    for row in tx.query("SELECT id, name FROM site WHERE region_id IS NOT NULL "
                        "AND region_id NOT IN (SELECT id FROM region)"):  # fmt: skip
        taken = tx.query("SELECT 1 FROM site WHERE region_id IS NULL AND name = ?", (row["name"],))
        name = aside(row["name"], row["id"]) if taken else row["name"]
        if taken:
            notes.append(_gave_way("name", row["name"], name))
        tx.execute("UPDATE site SET region_id = NULL, name = ? WHERE id = ?", (name, row["id"]))
    return notes


def _gave_way(text: str, old: str, new: str | None) -> str:
    """Say what a site of the peer's own gave up.

    Args:
        text: ``name`` or ``code``.
        old: What it was.
        new: What it is now; ``None`` for nothing.

    Returns:
        str: A line for the log.

    Raises:
        None
    """
    now = f"no {text}" if new is None else repr(new)
    return f"site of this node's own gives way to the primary's: {text} {old!r} is now {now}"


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


def leaving_regions(tx: SqliteTransaction, cols: tuple[str, ...],
                    rows: Iterable[tuple[object, ...]]) -> list[str]:  # fmt: skip
    """Name the regions that the copy is about to remove, because the primary lacks them.

    Args:
        tx: The writing transaction.
        cols: The columns of ``region``.
        rows: The snapshot's decoded regions.

    Returns:
        list[str]: One line for each, for the log.

    Raises:
        StorageError: If the read fails.
    """
    ids = {row[cols.index("id")] for row in rows}
    return [f"region {r['name']!r} of this node's own is not on the primary: removed"
            for r in tx.query("SELECT id, name FROM region ORDER BY id")
            if r["id"] not in ids]  # fmt: skip


def write_rows(tx: SqliteTransaction, table: str, mode: str, cols: tuple[str, ...],
               keys: tuple[str, ...], rows: Iterable[tuple[object, ...]]) -> int:  # fmt: skip
    """Write the snapshot's rows of one table.

    Args:
        tx: The writing transaction.
        table: A replicated table.
        mode: Its ``TABLES`` mode.
        cols: Its columns.
        keys: Its key columns.
        rows: The snapshot's decoded rows.

    Returns:
        int: Rows changed.

    Raises:
        DuplicateError: If a record of this node's own has the unique name of a row.
        StorageError: If a write fails.
    """
    changed = 0
    for row in rows:
        try:
            changed += write_row(tx, table, mode, cols, keys, row)
        except DuplicateError as exc:
            raise own_duplicate(tx, table, cols, row) or exc from None
    return changed


def own_duplicate(tx: SqliteTransaction, table: str, cols: tuple[str, ...],
                  row: Sequence[object]) -> DuplicateError | None:  # fmt: skip
    """Name this node's own record that has the unique name of a row of the primary.

    A person must find the record that is in the way, and the row that could
    not be written is the primary's.

    Args:
        tx: The writing transaction, after the write failed.
        table: A replicated table.
        cols: Its columns.
        row: The snapshot's decoded row.

    Returns:
        DuplicateError | None: The error to raise; ``None`` when no such record is found.

    Raises:
        StorageError: If the read fails.
    """
    scope, texts = UNIQUE_TEXTS.get(table, ((), ()))
    if scope or not texts:  # regions and sites have gone or made room before
        return None
    (text,) = texts
    name = row[cols.index(text)]
    found = tx.query(f"SELECT id FROM {table} WHERE {text} = ?", (name,))  # noqa: S608
    if not found:
        return None
    return DuplicateError(f"this node's own {table}", text, f"{name!r} ({key_text(found[0])})")


def make_way(tx: SqliteTransaction, cols: tuple[str, ...],
             rows: Sequence[tuple[object, ...]]) -> list[str]:  # fmt: skip
    """Give up each name or code of the peer's own sites that the primary has.

    A peer may hold a site that the primary lacks, and the migration gave both
    nodes unique codes and names in regions. The primary's site keeps its name
    on both nodes; the peer's own gets another one, or no code. Otherwise the
    copy would fail at every pull (MPOS-003). No other kind of record gives way:
    an account or a device of the peer's own stops the copy, so that a person
    decides.

    Args:
        tx: The writing transaction.
        cols: The columns of ``site``.
        rows: The snapshot's decoded sites, which are written next.

    Returns:
        list[str]: One line for each name or code given up, for the log.

    Raises:
        StorageError: If a read or write fails.
    """
    scope, texts = UNIQUE_TEXTS["site"]
    notes: list[str] = []
    ids = {row[cols.index("id")] for row in rows}
    found = tx.query(f"SELECT id, {', '.join((*scope, *texts))} FROM site")  # noqa: S608
    own = [r for r in found if r["id"] not in ids]
    for text in texts if own else ():
        within = scope if text == "name" else ()
        at = [cols.index(c) for c in (*within, text)]
        taken = {_key([row[i] for i in at]) for row in rows}
        for r in own:
            if r[text] is not None and _key([r[c] for c in (*within, text)]) in taken:
                value = None if text == "code" else aside(r[text], r["id"])
                notes.append(_gave_way(text, r[text], value))
                tx.execute(f"UPDATE site SET {text} = ? WHERE id = ?", (value, r["id"]))  # noqa: S608
    return notes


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
