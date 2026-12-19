"""SQLite metadata replica: export the replicated tables, and apply a pulled snapshot (MPOS-003).

The primary serves its replicated tables as rows in primary-key order; a
peer applies them in one transaction with deferred foreign keys:

- entity tables are upserted with the primary's exact columns, version
  included, and an unchanged row is not touched (so the closed-review and
  never-deleted triggers stay quiet: nothing is ever deleted from them,
  here or on the primary);
- membership tables (tags, groups), dashboards and the object-set store
  (ADR-038: reads, values and their pruned history) mirror the snapshot:
  rows it no longer holds are removed;
- regions are upserted, and a region the snapshot lacks is removed: the
  primary never deletes one, so it can only be left over from the peer's own
  migration, and its name would stop every copy (E.41);
- two records may have exchanged a unique name or code since the last pull, so
  the keys that change are moved out of the way first;
- identity history is append-only: new rows are added.

The peer's own collector row and every node-local table (sessions, kiosk
and replication tokens, login failures, audit, operations) are untouched.
A demoted primary's first pull replaces instead (``replace=True``,
``replica_replace``): every local row the snapshot lacks goes.

Dependencies:
    hashlib, json: The snapshot digest.
    vakr.adapters.sqlite.metadata.transaction: The unit of work's transaction.
    vakr.domain.paging, vakr.ports.metadata.replica: Cursors and value types.

Safety:
    Table and column names come from ``TABLES`` and ``PRAGMA table_info``
    only; values are always bound. Pages and the whole set are bounded (E.13).

Example:
    >>> TABLES[0], len(TABLES)
    (('tag', 'upsert'), 19)
"""

import hashlib
from collections.abc import Mapping, Sequence

from vakr.adapters.sqlite.metadata.replica_replace import (
    discard_divergent,
    drop_guards,
    restore_guards,
)
from vakr.adapters.sqlite.metadata.replica_rows import (
    MEMBERS,
    MIRROR,
    PRUNE,
    absent_keys,
    cursor_part,
    delete_rows,
    hash_rows,
    key_of,
)
from vakr.adapters.sqlite.metadata.replica_set import (
    MAX_PAGE_ROWS,
    MAX_SNAPSHOT_ROWS,
    TABLES,
    UNIQUE_TEXTS,
    verified,
)
from vakr.adapters.sqlite.metadata.replica_unique import (
    leaving_regions,
    make_way,
    park_changed,
    park_hids,
    rehome_sites,
    write_rows,
)
from vakr.adapters.sqlite.metadata.transaction import SqliteTransaction
from vakr.domain.errors import ValidationError
from vakr.domain.paging import decode_cursor, encode_cursor
from vakr.ports.metadata.replica import (
    MAX_DISCARDED,
    ApplyResult,
    DiscardedRow,
    ReplicaPage,
    ReplicaState,
    decode_cell,
    encode_cell,
)


class SqliteMetadataReplica:
    """The replicated tables of one metadata unit of work."""

    def __init__(self, tx: SqliteTransaction) -> None:
        """Bind to a unit of work's transaction.

        Args:
            tx: The transaction.

        Returns:
            None

        Raises:
            None
        """
        self._tx = tx
        self._schema: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {}

    def tables(self) -> tuple[str, ...]:
        """Name the replicated tables, parents before children.

        Args:
            None

        Returns:
            tuple[str, ...]: The tables.

        Raises:
            None
        """
        return tuple(t for t, _ in TABLES)

    def _columns(self, table: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """Return a table's columns and primary-key columns, in schema order.

        Args:
            table: A replicated table.

        Returns:
            tuple: ``(columns, key columns)``.

        Raises:
            ValidationError: If ``table`` is not replicated.
        """
        if table not in dict(TABLES):
            raise ValidationError(f"{table!r} is not a replicated table", field="kind")
        if table not in self._schema:
            info = self._tx.query(f"PRAGMA table_info({table})")  # allowlisted name
            cols = tuple(r["name"] for r in info)
            keys = tuple(
                r["name"] for r in sorted((r for r in info if r["pk"]), key=lambda r: r["pk"])
            )
            self._schema[table] = (cols, keys)
        return self._schema[table]

    def _select(self, table: str, after: Sequence[object] | None, limit: int) -> list:
        """Read rows of ``table`` in key order, after a key.

        Args:
            table: A replicated table.
            after: The last key read, or ``None`` from the start.
            limit: Most rows.

        Returns:
            list: The rows.

        Raises:
            StorageError: If the table cannot be read.
        """
        cols, keys = self._columns(table)
        where = f" WHERE ({', '.join(keys)}) > ({', '.join('?' * len(keys))})" if after else ""
        order = ", ".join(keys)
        sql = f"SELECT {', '.join(cols)} FROM {table}{where} ORDER BY {order} LIMIT ?"  # noqa: S608
        return self._tx.query(sql, (*(after or ()), limit))  # names from PRAGMA, values bound

    def page(self, table: str, cursor: str | None, limit: int) -> ReplicaPage:
        """Return one page of one replicated table; see ``MetadataReplica.page``.

        Args:
            table: The table.
            cursor: Previous ``next_cursor``, or ``None``.
            limit: 1 to ``MAX_PAGE_ROWS``.

        Returns:
            ReplicaPage: The page.

        Raises:
            ValidationError: For an unknown table, a bad cursor, or a bad limit.
        """
        cols, keys = self._columns(table)
        if not 1 <= limit <= MAX_PAGE_ROWS:
            raise ValidationError(f"limit must be 1 to {MAX_PAGE_ROWS}", field="limit")
        after = key_of(decode_cursor(cursor, len(keys))) if cursor else None
        rows = self._select(table, after, limit + 1)
        more, rows = len(rows) > limit, rows[:limit]
        encoded = tuple(tuple(encode_cell(r[c]) for c in cols) for r in rows)
        last = rows[-1] if rows else None
        nxt = encode_cursor(tuple(cursor_part(last[k]) for k in keys)) if more and last else None
        return ReplicaPage(table, cols, encoded, nxt)

    def state(self) -> ReplicaState:
        """Describe the replicated set: schema, digest, row counts.

        Args:
            None

        Returns:
            ReplicaState: The state, with this release's metadata schema version.

        Raises:
            ValidationError: Over ``MAX_SNAPSHOT_ROWS``.
        """
        digest, counts, total = hashlib.sha256(), {}, 0
        for table in self.tables():
            cols, _ = self._columns(table)
            rows = self._select(table, None, MAX_SNAPSHOT_ROWS + 1)
            total += len(rows)
            if total > MAX_SNAPSHOT_ROWS:
                raise ValidationError(
                    f"replicated metadata exceeds {MAX_SNAPSHOT_ROWS} rows (E.13)"
                )
            counts[table] = len(rows)
            hash_rows(digest, table, (tuple(encode_cell(r[c]) for c in cols) for r in rows))
        # Imported here: the store module builds units of work, which build this class.
        from vakr.adapters.sqlite.metadata.store import metadata_family

        schema = max(m.version for m in metadata_family().migrations)
        return ReplicaState(schema, digest.hexdigest(), counts)

    def apply(self, snapshot: Mapping[str, tuple[ReplicaPage, ...]], digest: str, *,
              replace: bool = False) -> ApplyResult:  # fmt: skip
        """Apply a pulled snapshot; see ``MetadataReplica.apply``. The caller commits.

        Args:
            snapshot: Pages by table.
            digest: The primary's advertised digest.
            replace: Remove or overwrite every local row the snapshot lacks
                (``vakr.adapters.sqlite.metadata.replica_replace``).

        Returns:
            ApplyResult: Rows written and removed per table, and what was discarded.

        Raises:
            ValidationError: Incomplete, other columns, or a digest mismatch.
        """
        rows = verified(snapshot, digest, lambda table: self._columns(table)[0])
        self._tx.begin_write()
        self._tx.execute("PRAGMA defer_foreign_keys = ON")  # parents and children land together
        guards = drop_guards(self._tx, self.tables()) if replace else []
        written: dict[str, int] = {}
        removed: dict[str, int] = {}
        discarded: list[DiscardedRow] = []
        notes: list[str] = []
        for table, mode in TABLES:
            cols, keys = self._columns(table)
            decoded = [tuple(decode_cell(v) for v in row) for row in rows[table]]
            found = discard_divergent(self._tx, table, mode, cols, keys, decoded) if replace else []
            discarded += found
            removed[table] = sum(1 for d in found if d.change == "removed")
            if table == "region":
                notes += leaving_regions(self._tx, cols, decoded)
            if mode in (MEMBERS, MIRROR, PRUNE):
                removed[table] += self._remove_absent(table, cols, keys, decoded)
            if table in UNIQUE_TEXTS:
                if table == "site":  # a region of the peer's own is gone by now
                    notes += make_way(self._tx, cols, decoded)
                park_changed(self._tx, table, cols, UNIQUE_TEXTS[table], decoded)
                park_hids(self._tx, table, cols, decoded)
            written[table] = write_rows(self._tx, table, mode, cols, keys, decoded)
        notes += rehome_sites(self._tx)
        restore_guards(self._tx, guards)
        return ApplyResult(written, removed, tuple(discarded[:MAX_DISCARDED]), len(discarded),
                           tuple(notes[:MAX_DISCARDED]))  # fmt: skip

    def _remove_absent(self, table: str, cols: tuple[str, ...], keys: tuple[str, ...],
                       rows: Sequence[tuple[object, ...]]) -> int:  # fmt: skip
        """Delete the local rows the snapshot lacks, under a dropped guard where there is one.

        Args:
            table: A replicated table.
            cols: Its columns.
            keys: Its key columns.
            rows: The snapshot's decoded rows.

        Returns:
            int: Rows deleted.

        Raises:
            StorageError: If the write fails.
        """
        gone = absent_keys(self._tx, table, cols, keys, rows)
        if not gone:  # the usual case changes no trigger
            return 0
        guards = drop_guards(self._tx, (table,))
        removed = delete_rows(self._tx, table, keys, gone)
        restore_guards(self._tx, guards)
        return removed
