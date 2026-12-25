"""What keeps a process's copy of the inventory true, over the memory store (E.61 #22).

The records are in memory already, so nothing is saved here: the reference answers of
``InventoryCopyReader``, which the SQLite adapter must give too.

Dependencies:
    vakr.adapters.memory: The transaction, the interface order, and the change counter.

Safety:
    Read-only.

Example:
    >>> from vakr.adapters.memory.metadata_store import MemoryMetadataStore, Transaction
    >>> MemoryInventoryCopyReader(Transaction(MemoryMetadataStore())).stamp().counter
    0
"""

from collections.abc import Hashable, Mapping, Sequence

from vakr.adapters.memory import metadata_specs as specs
from vakr.adapters.memory.metadata_reviews import change_counter
from vakr.adapters.memory.metadata_store import Transaction
from vakr.domain.enums import InterfaceLifecycle
from vakr.domain.errors import ValidationError
from vakr.domain.ids import DeviceId
from vakr.domain.interfaces import Interface
from vakr.ports.metadata.inventory_copy import InventoryStamp
from vakr.ports.metadata.inventory_values import MAX_DEVICES_PER_READ


class MemoryInventoryCopyReader:
    """The stamp, the interfaces, and the counts, in one unit of work."""

    def __init__(self, tx: Transaction) -> None:
        """Bind to a transaction.

        Args:
            tx: The unit of work's transaction.

        Returns:
            None

        Raises:
            None
        """
        self._tx = tx

    def stamp(self) -> InventoryStamp:
        """Return the inventory's stamp; see ``InventoryCopyReader``.

        Args:
            None

        Returns:
            InventoryStamp: The stamp; the memory store has no resync.

        Raises:
            None
        """
        return InventoryStamp(change_counter(self._tx), 0)

    def interfaces(self, held: Sequence[Interface], limit: int  # noqa: ARG002 - the port's
                   ) -> tuple[tuple[Interface, ...], bool]:  # fmt: skip
        """Return the interfaces in list order; see ``InventoryCopyReader``.

        Args:
            held: Not needed: the store holds the records themselves.
            limit: Most interfaces.

        Returns:
            tuple[tuple[Interface, ...], bool]: The interfaces, and True when more exist.

        Raises:
            None
        """
        found = sorted(self._tx.records("interface"), key=specs.INTERFACE.sort_key)
        return tuple(found[:limit]), len(found) > limit

    def interface_counts(self, limit: int) -> tuple[dict[DeviceId, tuple[int, int]], bool]:
        """Count each device's interfaces; see ``InventoryCopyReader``.

        Args:
            limit: Most interfaces to count.

        Returns:
            tuple[dict[DeviceId, tuple[int, int]], bool]: ``(active, total)`` by device, and
            True when there were more.

        Raises:
            None
        """
        every, _ = self.interfaces((), len(self._tx.records("interface")))
        kept = [i for i in every if i.lifecycle is not InterfaceLifecycle.RETIRED]
        counts: dict[DeviceId, tuple[int, int]] = {}
        for i in kept[:limit]:
            active, total = counts.get(i.device_id, (0, 0))
            counts[i.device_id] = (active + (i.lifecycle is InterfaceLifecycle.ACTIVE), total + 1)
        return counts, len(kept) > limit

    def set_stamps(
        self, device_ids: Sequence[DeviceId], set_names: Sequence[str]
    ) -> Mapping[DeviceId, Hashable]:
        """Return the last reads of some devices' sets; see ``InventoryCopyReader``.

        Args:
            device_ids: 0 to ``MAX_DEVICES_PER_READ`` devices.
            set_names: The object sets that count.

        Returns:
            Mapping[DeviceId, Hashable]: A stamp for each device with a read.

        Raises:
            ValidationError: For too many devices.
        """
        if len(device_ids) > MAX_DEVICES_PER_READ:
            raise ValidationError(f"read at most {MAX_DEVICES_PER_READ} devices at once",
                                  field="device_ids")  # fmt: skip
        wanted = set(device_ids)
        found: dict[DeviceId, frozenset[object]] = {}
        for row in self._tx.records("inventory_read"):
            read = row.item
            if read.device_id in wanted and read.set_name in set_names:
                found[read.device_id] = found.get(read.device_id, frozenset()) | {read}
        return found
