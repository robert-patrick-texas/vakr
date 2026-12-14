"""Devices in SQLite: the lookup by a key in hirdir, and admin-state changes (META-009, META-016).

Dependencies:
    vakr.adapters.sqlite.metadata.table: Get, list, add, update and the change of owner.

Safety:
    Nothing here deletes; ``RETIRED`` is the soft delete. Every value is bound.

Example:
    >>> SqliteDeviceRepository(tx, DEVICE).get_by_hid(hid)  # doctest: +SKIP
"""

from dataclasses import replace
from datetime import datetime
from uuid import UUID

from vakr.adapters.sqlite.metadata.table import SqliteTable
from vakr.domain.enums import AdminState
from vakr.domain.ids import DeviceId
from vakr.domain.inventory import DEVICE_FIXED_FIELDS, Device, ManagedBy
from vakr.ports.metadata.filters import DeviceFilter


class SqliteDeviceRepository(SqliteTable[Device, DeviceId, DeviceFilter]):
    """Devices, with the lookup by a key in hirdir and admin-state changes."""

    def get_by_hid(self, hid: UUID) -> Device | None:
        """Find a device by its key in hirdir (META-016).

        Args:
            hid: The key.

        Returns:
            Device | None: The device in use with it, else a retired one, else ``None``.

        Raises:
            StorageError: If the store cannot be read.
        """
        # A retired device may have had the key before: the one in use comes first.
        order = "ORDER BY admin_state = 'retired', id LIMIT 1"
        found = self._decode(self._tx.query(f"{self._select} WHERE hid = ? {order}", (hid.bytes,)))
        return found[0] if found else None

    def set_admin_state(
        self, device_id: DeviceId, state: AdminState, *, expected_version: int, writer: ManagedBy,
        at: datetime,
    ) -> Device:  # fmt: skip
        """Change admin state; ``RETIRED`` is the soft delete (META-009).

        Args:
            device_id: The device.
            state: New state.
            expected_version: Version the caller read.
            writer: The source making the change.
            at: Change time (UTC), stored as ``updated_at``.

        Returns:
            Device: The stored device.

        Raises:
            NotFoundError: If the device does not exist.
            OwnershipError: If ``writer`` does not own it.
            ConflictError: If ``expected_version`` is stale.
        """
        self._tx.begin_write()
        stored = self._stored(device_id)
        changed = replace(stored, own_admin_state=state, updated_at=at, version=expected_version)
        return self._replace(stored, changed, writer, DEVICE_FIXED_FIELDS)
