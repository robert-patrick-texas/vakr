"""The store of object-set values: current values, last reads and history (ADR-038, META-001).

One store keeps what every object set read from every device: the system
group, ENTITY-MIB's chassis and stack rows, a stack's members, and later the
operators' own sets. ``vakr.domain.observed`` and
``vakr.domain.observed_identity`` derive the hardware from it.

Dependencies:
    collections.abc, typing: The protocol.
    vakr.domain: IDs and the stored records.

Safety:
    Values are what devices report about themselves; never a credential.

Example:
    >>> sorted(n for n in dir(InventoryValueRepository) if not n.startswith("_"))
    ['drop_set', 'history', 'replace_set', 'sets']
"""

from collections.abc import Sequence
from typing import Protocol

from vakr.domain.ids import DeviceId
from vakr.domain.object_sets import MAX_CHANGES_PER_DEVICE
from vakr.domain.set_values import SetRead, SetValue, StoredSet, ValueChange

MAX_DEVICES_PER_READ = 1000
"""Devices one ``sets`` call reads: a page of a device list or an export (E.46)."""


class InventoryValueRepository(Protocol):
    """Object-set values in one unit of work."""

    def sets(
        self, device_ids: Sequence[DeviceId], set_names: Sequence[str] | None = None
    ) -> dict[DeviceId, dict[str, StoredSet]]:
        """Return the stored sets of some devices, in one query whatever their number.

        Args:
            device_ids: 0 to ``MAX_DEVICES_PER_READ`` devices.
            set_names: The sets to read; ``None`` reads every set.

        Returns:
            dict[DeviceId, dict[str, StoredSet]]: Device to set name to what is stored.
            A device or a set never read is absent.

        Raises:
            ValidationError: For more than ``MAX_DEVICES_PER_READ`` devices.
            StorageError: If the store cannot be read.
        """
        ...

    def replace_set(self, read: SetRead, values: Sequence[SetValue], *,
                    source: str) -> tuple[ValueChange, ...]:  # fmt: skip
        """Store a read of one set on one device, with its history (DISC-008).

        The read replaces the set's values but for those of the objects that
        failed; a failed read keeps them all. Each value that changed, appeared
        or went is appended to the history, unless this is the set's first read
        on the device. The device's history is then pruned to its newest
        ``MAX_CHANGES_PER_DEVICE``. The caller commits.

        Args:
            read: The read.
            values: What it read, each with ``since`` at the read time.
            source: What read it, such as ``discovery``.

        Returns:
            tuple[ValueChange, ...]: The changes appended to the history.

        Raises:
            ValidationError: If a value is of another device or set, or too many.
            StorageError: If the store cannot be written.
        """
        ...

    def drop_set(self, device_id: DeviceId, set_name: str) -> None:
        """Remove a set's values and last read from a device that no longer takes it.

        The history stays: it records what the device changed, and vakr only
        stopped asking (E.46). A later read of the set is a new baseline. The
        caller commits.

        Args:
            device_id: The device.
            set_name: The set.

        Returns:
            None

        Raises:
            StorageError: If the store cannot be written.
        """
        ...

    def history(self, device_id: DeviceId, *,
                limit: int = MAX_CHANGES_PER_DEVICE) -> tuple[ValueChange, ...]:  # fmt: skip
        """Return a device's changes, newest first.

        Args:
            device_id: The device.
            limit: Most changes, 1 to ``MAX_CHANGES_PER_DEVICE``.

        Returns:
            tuple[ValueChange, ...]: The changes; empty for an unknown device.

        Raises:
            ValidationError: For a limit out of range.
            StorageError: If the store cannot be read.
        """
        ...


class InventoryValueRepositories(Protocol):
    """The part of the metadata unit of work that holds object-set values."""

    @property
    def inventory_values(self) -> InventoryValueRepository:
        """Object-set values in this unit of work.

        Args:
            None

        Returns:
            InventoryValueRepository: The repository.

        Raises:
            None
        """
        ...
