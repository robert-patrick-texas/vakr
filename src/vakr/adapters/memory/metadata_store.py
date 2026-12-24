"""Committed metadata state and the per-unit-of-work transaction overlay.

``MemoryMetadataStore`` holds committed records, one dict per table. A
``Transaction`` layers a unit of work's uncommitted changes over it: reads
see the latest committed data plus the unit's own changes (read committed),
and ``commit`` re-checks every change against committed state under a lock
before applying all of them, so a concurrent edit becomes a
``ConflictError`` instead of a lost update (DB-003) and a failed commit
applies nothing (DB-002).

Authentication tables (M4, E.12) differ in two ways: users are unique by
``username`` rather than ``name``, and sessions, kiosk tokens, and login
failures are unversioned rows that can be deleted. A deletion is staged as
a tombstone, and those tables skip the version check (last writer wins,
which is what a "last seen" time or a failure counter needs).

Dependencies:
    threading: The commit lock.
    vakr.domain.errors: Conflict and duplicate errors.
    vakr.domain.regions: How region names compare.

Safety:
    Records are frozen dataclasses, so sharing them between transactions
    cannot leak uncommitted changes.

Example:
    >>> from uuid import uuid7
    >>> Transaction(MemoryMetadataStore()).get("device", uuid7()) is None
    True
"""

import threading
from collections.abc import Callable, Hashable, Iterable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from vakr.domain.enums import AdminState
from vakr.domain.errors import ConflictError, DuplicateError
from vakr.domain.inventory import Device
from vakr.domain.regions import fold_case

TABLES = (
    "device", "interface", "site", "tag", "group", "policy", "collector",
    "identity_history", "audit", "review", "user", "session", "kiosk_token", "login_failure",
    "dashboard", "replication_token",
    "operation", "region", "inventory_read", "inventory_value", "inventory_change",
    "model_catalog", "keyword", "lifecycle_log", "device_place", "display_setting",
)  # fmt: skip


@dataclass(frozen=True, slots=True)
class UniqueKey:
    """A natural key of a table besides the ID.

    Attributes:
        field: The field an error names.
        value: The value no two records share; ``None`` when a record has none.
    """

    field: str
    value: Callable[[Any], Hashable]


def _device_hid(device: Device) -> UUID | None:
    """Return a device's key in hirdir, which no other device in use may have (META-016).

    Args:
        device: The device.

    Returns:
        UUID | None: The key; ``None`` for a retired device.

    Raises:
        None
    """
    return None if device.admin_state is AdminState.RETIRED else device.hid


_NAME = (UniqueKey("name", lambda r: r.name),)
_HID = UniqueKey("hid", lambda r: None if r.retired else r.hid)
UNIQUE = {
    "device": (*_NAME, UniqueKey("hid", _device_hid)), "tag": _NAME, "group": _NAME,
    "policy": _NAME, "collector": _NAME,
    "user": (UniqueKey("username", lambda r: r.username),), "dashboard": _NAME,
    "region": (UniqueKey("name", lambda r: (r.parent_id, fold_case(r.name))), _HID),
    "site": (UniqueKey("name", lambda s: (s.region_id, s.name)),
             UniqueKey("code", lambda s: s.code and fold_case(s.code)), _HID),
}  # fmt: skip
"""Natural keys by table: a name is unique in a region's parent and in a site's region (E.41)."""
UNVERSIONED = frozenset({"session", "kiosk_token", "login_failure", "replication_token",
                         "inventory_read", "inventory_value", "inventory_change",
                         "model_catalog", "lifecycle_log", "device_place"})  # fmt: skip
TOMBSTONE: Any = object()
"""Staged in ``pending`` for a row this transaction deleted."""


def require_unique(table: str, record: Any, others: Iterable[Any]) -> None:
    """Refuse a record whose natural key another record has.

    Args:
        table: Table name.
        record: The record to store.
        others: The records to compare with; the record itself is skipped.

    Returns:
        None

    Raises:
        DuplicateError: If a key is taken.
    """
    compared = [other for other in others if other.id != record.id] if table in UNIQUE else []
    for key in UNIQUE.get(table, ()):
        value = key.value(record)
        if value is not None and any(key.value(other) == value for other in compared):
            raise DuplicateError(table, key.field, getattr(record, key.field))


class MemoryMetadataStore:
    """Committed metadata records, shared by every unit of work on this store.

    Attributes:
        lock: Serialises commits.
        tables: Table name to ``{id: record}``.
    """

    def __init__(self) -> None:
        """Create an empty store.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        self.lock = threading.Lock()
        self.tables: dict[str, dict[UUID, Any]] = {name: {} for name in TABLES}


class Transaction:
    """Uncommitted changes of one unit of work, layered over the store."""

    def __init__(self, store: MemoryMetadataStore) -> None:
        """Start an empty transaction.

        Args:
            store: The committed state.

        Returns:
            None

        Raises:
            None
        """
        self.store = store
        self.pending: dict[str, dict[UUID, Any]] = {name: {} for name in TABLES}
        self.based_on: dict[tuple[str, UUID], int | None] = {}

    def get(self, table: str, key: UUID) -> Any:
        """Return a record as this transaction sees it.

        Args:
            table: Table name.
            key: Record ID.

        Returns:
            Any: The record, or ``None``.

        Raises:
            None
        """
        if key in self.pending[table]:
            staged = self.pending[table][key]
            return None if staged is TOMBSTONE else staged
        return self.store.tables[table].get(key)

    def records(self, table: str) -> list[Any]:
        """Return every record of a table as this transaction sees it.

        Args:
            table: Table name.

        Returns:
            list[Any]: Committed records overlaid with pending ones.

        Raises:
            None
        """
        merged = dict(self.store.tables[table])
        merged.update(self.pending[table])
        return [record for record in merged.values() if record is not TOMBSTONE]

    def put(self, table: str, record: Any, based_on: int | None) -> None:
        """Stage a new (``based_on=None``) or changed record.

        Args:
            table: Table name.
            record: The record to store.
            based_on: Committed version the change was based on.

        Returns:
            None

        Raises:
            None
        """
        slot = (table, record.id)
        if slot not in self.based_on:
            self.based_on[slot] = based_on
        self.pending[table][record.id] = record

    def delete(self, table: str, key: UUID) -> None:
        """Stage the removal of a row from an unversioned table or of a dashboard.

        Args:
            table: Table name; one of ``UNVERSIONED``, or ``dashboard``.
            key: Record ID.

        Returns:
            None

        Raises:
            None
        """
        self.pending[table][key] = TOMBSTONE

    def commit(self) -> None:
        """Apply every staged change atomically, or none.

        Args:
            None

        Returns:
            None

        Raises:
            ConflictError: If a changed record was committed by someone else first.
            DuplicateError: If an ID or name was taken by someone else first.
        """
        try:
            with self.store.lock:
                for (table, key), based_on in self.based_on.items():
                    self._check(table, key, based_on)
                for table, records in self.pending.items():
                    for key, record in records.items():
                        if record is TOMBSTONE:
                            self.store.tables[table].pop(key, None)
                        else:
                            self.store.tables[table][key] = record
        finally:
            # A failed commit leaves nothing staged, like a failed SQL COMMIT.
            self.rollback()

    def rollback(self) -> None:
        """Discard every staged change.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        self.pending = {name: {} for name in TABLES}
        self.based_on = {}

    def _check(self, table: str, key: UUID, based_on: int | None) -> None:
        """Re-validate one staged change against committed state.

        Args:
            table: Table name.
            key: Record ID.
            based_on: Committed version the change was based on, or ``None`` if new.

        Returns:
            None

        Raises:
            ConflictError: If the committed version moved.
            DuplicateError: If the record is new but its ID or name is taken.
        """
        if table in UNVERSIONED:
            return
        committed = self.store.tables[table].get(key)
        if based_on is None and committed is not None:
            raise DuplicateError(table, "id", key)
        if based_on is not None and committed is not None and committed.version != based_on:
            raise ConflictError(
                table, key, expected_version=based_on, actual_version=committed.version
            )
        staged = self.pending[table].get(key)
        if staged is TOMBSTONE:
            return  # a deletion frees its name; there is nothing to compare
        pending, stored = self.pending[table], self.store.tables[table].values()
        require_unique(table, staged, (other for other in stored if other.id not in pending))
