"""Discovery at the collector's start: the address and key of each device's last read (E.48 #7).

The discovery runner keeps, in memory, each device as it last walked it, so a
new poll address or hirdir key starts a discovery within ``discovery_spread_s``
(E.46 #60, ``discovery_due`` rule 5). A restart loses that memory. So the
collector's start reads the address and the key that each device's stored reads
were made with, and hands them to the runner before its first re-plan. A peer
does so for the devices that it walks for the primary (MPOS-010). The stored
``system`` set stands for every set: each discovery that answered writes it
(E.46 #2), and all reads of one discovery carry the same address and key. A
device with no stored read keeps its schedule.

Dependencies:
    asyncio: The worker thread for the metadata database.
    vakr.inventory.source.seen: The read, ``MAX_DEVICES_PER_READ`` devices to a query.
    vakr.app.collector.discovery_sets: Which devices' sets this node reads.

Safety:
    Reads only, once at start. A failed read is logged with its error type and
    changes nothing: each device keeps its slot.

Example:
    >>> remember_reads.__name__
    'remember_reads'
"""

import asyncio
import logging

from vakr.app.collector.discovery import DiscoveryRunner
from vakr.app.collector.discovery_due import PolledAs
from vakr.app.collector.discovery_sets import SetReadingInventory
from vakr.app.collector.inventory import InventorySource
from vakr.domain.ids import DeviceId
from vakr.domain.object_sets import SYSTEM_SET
from vakr.inventory.source.seen import stored_sets
from vakr.ports.metadata import MetadataUnitOfWorkFactory

_LOG = logging.getLogger(__name__)


def read_polled_as(
    inventory: SetReadingInventory, uow_factory: MetadataUnitOfWorkFactory
) -> dict[DeviceId, PolledAs]:
    """Read the address and the hirdir key of each device's stored reads (blocking; worker thread).

    Args:
        inventory: Which devices this collector polls, and whose sets it reads.
        uow_factory: Units of work on the metadata database.

    Returns:
        dict[DeviceId, PolledAs]: ``(poll_address, hid)`` by device; a device never read
        is absent.

    Raises:
        StorageError: If the metadata database cannot be read.
    """
    ids = [d.id for d in inventory.devices() if inventory.reads_sets(d.id)]
    with uow_factory() as uow:
        found = stored_sets(uow, ids, (SYSTEM_SET,))
    return {device_id: sets[SYSTEM_SET].read.polled_as for device_id, sets in found.items()}


async def remember_reads(
    inventory: InventorySource, uow_factory: MetadataUnitOfWorkFactory, runner: DiscoveryRunner
) -> None:
    """Give the discovery runner the stored address and key of each device it walks (E.48 #7).

    Args:
        inventory: The collector's inventory.
        uow_factory: Units of work on the metadata database.
        runner: The discovery runner, before its first re-plan.

    Returns:
        None

    Raises:
        None
    """
    if not isinstance(inventory, SetReadingInventory):
        return  # a test's inventory without object sets
    try:
        runner.read_as = await asyncio.to_thread(read_polled_as, inventory, uow_factory)
    except Exception as exc:  # noqa: BLE001 - discovery keeps each device's slot
        _LOG.warning(
            "cannot read the stored reads (%s); a device whose address or hirdir key changed "
            "while the collector was stopped waits for its discovery slot",
            type(exc).__name__,
            extra={"event_id": "collector.reads_unavailable"},
        )
