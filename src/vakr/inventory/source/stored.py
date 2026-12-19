"""The inventory as vakr has it, read once for a plan against a bundle (META-018, E.43).

Every region, site and device is read, retired ones too, because a record that
ended may come back, and because its name is still taken. Of the interfaces
only those of the devices with a key in hirdir are read: circuits land there.
Of the devices that are vakr's own, the ``sysName`` that each reported is read,
for the first match (E.43 #8).

Dependencies:
    vakr.inventory.reads: Bounded lists.
    vakr.inventory.source.seen: What discovery stored, a page at a time.

Safety:
    Reads only, inside the caller's unit of work.

Example:
    >>> Stored().devices
    {}
"""

from collections.abc import Collection
from dataclasses import dataclass, field
from uuid import UUID

from vakr.domain.enums import AdminState, InterfaceLifecycle
from vakr.domain.interfaces import Interface
from vakr.domain.inventory import Device, Site
from vakr.domain.regions import Region
from vakr.domain.source import HIRDIR
from vakr.inventory.reads import all_devices, all_regions, all_sites, device_interfaces
from vakr.inventory.source.seen import sys_names
from vakr.ports.metadata import MetadataUnitOfWork


@dataclass(frozen=True, slots=True)
class Stored:
    """Every record that a plan compares with, by vakr's own ID.

    Attributes:
        regions: The regions.
        sites: The sites.
        devices: The devices.
        interfaces: The interfaces in use of each device that has a key in hirdir.
        sys_names: The ``sysName`` of each device that is vakr's own, in small letters.
    """

    regions: dict[UUID, Region] = field(default_factory=dict)
    sites: dict[UUID, Site] = field(default_factory=dict)
    devices: dict[UUID, Device] = field(default_factory=dict)
    interfaces: dict[UUID, tuple[Interface, ...]] = field(default_factory=dict)
    sys_names: dict[UUID, str] = field(default_factory=dict)


def in_use(record: Region | Site | Device) -> bool:
    """Tell whether a record is not retired.

    Args:
        record: The record.

    Returns:
        bool: ``False`` for a retired one.

    Raises:
        None
    """
    if isinstance(record, Device):
        return record.admin_state is not AdminState.RETIRED
    return not record.retired


def by_hid[R: (Region, Site, Device)](records: Collection[R]) -> dict[UUID, R]:
    """Index records by their key in hirdir.

    A retired record may have had a key before. The one in use has it now. Where none is in
    use, hirdir's own counts, and then the newest.

    Args:
        records: Records of one kind.

    Returns:
        dict[UUID, R]: The record that each key names.

    Raises:
        None
    """
    best_last = sorted(records, key=lambda r: (in_use(r), r.managed_by == HIRDIR, r.id))
    return {r.hid: r for r in best_last if r.hid is not None}


def load_stored(uow: MetadataUnitOfWork) -> Stored:
    """Read what a plan needs.

    Args:
        uow: The open unit of work.

    Returns:
        Stored: The records.

    Raises:
        StorageError: If the store fails, or holds more than one list returns.
    """
    devices = all_devices(uow)
    interfaces: dict[UUID, tuple[Interface, ...]] = {
        d.id: tuple(i for i in device_interfaces(uow, d.id)
                    if i.lifecycle is not InterfaceLifecycle.RETIRED)
        for d in devices if d.hid is not None
    }  # fmt: skip
    own = [d.id for d in devices if d.managed_by != HIRDIR]
    return Stored({r.id: r for r in all_regions(uow)}, {s.id: s for s in all_sites(uow)},
                  {d.id: d for d in devices}, interfaces, dict(sys_names(uow, own)))  # fmt: skip
