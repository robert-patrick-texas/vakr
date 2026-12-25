"""Port for what a process asks to keep its copy of the inventory true (E.29, E.61 #22).

A web page needs the whole inventory at once, and reading it anew for each answer costs
more than anything else in the answer. So a process keeps a copy, and this port says when
the copy is out of date and what to read then: the interfaces that changed, not all of
them, and counts that the store adds up itself.

Dependencies:
    vakr.domain: Records and IDs.

Safety:
    Read-only and bounded: every method takes its limit from the caller (E.29).

Example:
    >>> sorted(n for n in dir(InventoryCopyReader) if not n.startswith("_"))
    ['interface_counts', 'interfaces', 'set_stamps', 'stamp']
"""

from collections.abc import Hashable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from vakr.domain.ids import DeviceId
from vakr.domain.interfaces import Interface


@dataclass(frozen=True, slots=True)
class InventoryStamp:
    """When a copy of the inventory was read; the same stamp means the same inventory.

    Attributes:
        counter: ``MetadataUnitOfWork.change_counter``, which every change moves up.
        replaced: Changes when a resync may have put other records in the place of these
            without moving a version up (MPOS-003): then nothing of a copy is kept.
    """

    counter: int
    replaced: int


class InventoryCopyReader(Protocol):
    """What a copy of the inventory is checked and read with, in one unit of work."""

    def stamp(self) -> InventoryStamp:
        """Return the stamp of the inventory as this unit of work sees it.

        Args:
            None

        Returns:
            InventoryStamp: The stamp.

        Raises:
            StorageError: If the store cannot be read.
        """
        ...

    def interfaces(self, held: Sequence[Interface], limit: int
                   ) -> tuple[tuple[Interface, ...], bool]:  # fmt: skip
        """Return the interfaces, retired included, in the order of ``interfaces.list_page``.

        Args:
            held: What the caller read before, under a stamp with the same ``replaced``. An
                interface whose version did not move is returned from here, not read again.
            limit: Most interfaces.

        Returns:
            tuple[tuple[Interface, ...], bool]: The interfaces, and True when more exist.

        Raises:
            StorageError: If the store cannot be read, or a record is not valid.
        """
        ...

    def interface_counts(self, limit: int) -> tuple[dict[DeviceId, tuple[int, int]], bool]:
        """Count each device's interfaces that are not retired.

        Args:
            limit: Most interfaces to count, in the order of ``interfaces.list_page``.

        Returns:
            tuple[dict[DeviceId, tuple[int, int]], bool]: ``(active, total)`` of each device
            that has one, and True when there were more than ``limit``.

        Raises:
            StorageError: If the store cannot be read.
        """
        ...

    def set_stamps(
        self, device_ids: Sequence[DeviceId], set_names: Sequence[str]
    ) -> Mapping[DeviceId, Hashable]:
        """Return a stamp for what discovery stored of some devices (ADR-038).

        Args:
            device_ids: 0 to ``MAX_DEVICES_PER_READ`` devices.
            set_names: The object sets that count.

        Returns:
            Mapping[DeviceId, Hashable]: The same stamp means the same values; a device of
            which none of the sets was ever read is absent.

        Raises:
            ValidationError: For more than ``MAX_DEVICES_PER_READ`` devices.
            StorageError: If the store cannot be read.
        """
        ...


class InventoryCopyRepositories(Protocol):
    """The part of the metadata unit of work that keeps a copy of the inventory true."""

    @property
    def inventory_copy(self) -> InventoryCopyReader:
        """What a copy of the inventory is checked and read with.

        Args:
            None

        Returns:
            InventoryCopyReader: The reader.

        Raises:
            None
        """
        ...
