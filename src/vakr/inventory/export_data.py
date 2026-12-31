"""Read stored inventory for ``vakr inventory export``, bounded and ordered (META-010, E.38).

An export lists sites, devices, and interface annotations with their UUIDs
and owners, so a spreadsheet edit or a move to another node keeps every
identity. What it includes (E.38):

- regions, sites and devices whose owner passes ``--owner`` (``all``, ``file``, or
  ``api``); devices that are enabled, in maintenance or Ping, plus a disabled or
  retired device whose interfaces ``inventory.toml`` still governs, so a
  ``--owner file`` export plans against storage as no changes;
- interfaces of those devices that are not retired and have an annotation,
  a vakr tag, or a comment, or that ``inventory.toml`` governs; with
  ``unannotated`` every other one too, the META-013 classification list.
  An interface whose name no file could write (empty, over 255
  characters, control characters) is left out.

Order is by name, then UUID, so the same storage gives the same bytes.
The counts are bounded by what one import file may hold (E.26), so every
export can be imported again.

Dependencies:
    vakr.inventory.reads, catalog, snapshot: Bounded reads and names.

Safety:
    Read-only. Device records name credentials, never secrets.

Example:
    >>> keeps("api", API_MANAGED), keeps("file", API_MANAGED)
    (True, False)
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from vakr.domain.enums import InterfaceLifecycle, ManagedByKind
from vakr.domain.ids import DeviceId
from vakr.domain.interfaces import Interface, InterfaceAnnotation
from vakr.domain.inventory import Site
from vakr.domain.maker import maker
from vakr.domain.model_catalog import ModelIndex, model_label, recognized
from vakr.domain.observed_identity import HARDWARE_SETS, device_hardware
from vakr.domain.ownership import API_MANAGED, ManagedBy
from vakr.domain.region_tree import RegionTree
from vakr.domain.regions import Region
from vakr.domain.source import POLLED
from vakr.inventory.catalog import group_names, tag_names
from vakr.inventory.model import FILE_OWNER
from vakr.inventory.parse import MAX_ANNOTATIONS, MAX_DEVICES
from vakr.inventory.parse_fields import MAX_NAME
from vakr.inventory.places import RegionNames, SiteNames
from vakr.inventory.reads import all_devices, all_regions, all_sites, device_interfaces
from vakr.inventory.snapshot import StoredDevice, StoredInterface
from vakr.inventory.source.seen import stored_sets
from vakr.ports.metadata import MetadataUnitOfWork

__all__ = ["API_MANAGED", "OWNERS", "ExportError", "ExportSet", "keeps", "load_export"]

OWNERS = ("all", "file", "api")


class ExportError(ValueError):
    """The export would exceed what one import file may hold."""


@dataclass(frozen=True, slots=True)
class ExportSet:
    """What one export lists, already ordered.

    Attributes:
        owner: The ``--owner`` filter.
        sites: Sites by name.
        devices: Devices by name.
        interfaces: Interfaces by device name, then interface name.
        regions: Regions, parents before the regions inside them.
        names: The names of every stored region.
        observed: Each device's maker by the one rule (E.76), observed PID and serial
            number, for the CSV's information columns; ``None`` for none (ADR-038).
    """

    owner: str
    sites: tuple[Site, ...]
    devices: tuple[StoredDevice, ...]
    interfaces: tuple[StoredInterface, ...]
    regions: tuple[Region, ...]
    names: RegionNames
    observed: Mapping[DeviceId, dict[str, str | None]] = field(default_factory=dict)


def keeps(owner: str, managed_by: ManagedBy) -> bool:
    """Tell whether a record's owner passes the ``--owner`` filter.

    What hirdir manages is in neither ``file`` nor ``api``: ``inventory.toml`` can't hold it.

    Args:
        owner: ``all``, ``file``, or ``api``.
        managed_by: The record's owner.

    Returns:
        bool: ``True`` when the record is exported.

    Raises:
        None
    """
    wanted = {"file": managed_by == FILE_OWNER, "api": managed_by.kind is ManagedByKind.API}
    return wanted.get(owner, True)


def _listed(i: Interface, unannotated: bool) -> bool:
    """Tell whether an interface gets an annotation row.

    Args:
        i: The interface.
        unannotated: Include interfaces with nothing set.

    Returns:
        bool: ``True`` to export it.

    Raises:
        None
    """
    if i.lifecycle is InterfaceLifecycle.RETIRED or not i.if_name or len(i.if_name) > MAX_NAME:
        return False
    if not i.if_name.isprintable() or i.if_name != i.if_name.strip():
        return False
    noted = i.annotation != InterfaceAnnotation() or bool(i.tags) or bool(i.comment)
    return unannotated or noted or i.managed_by.kind is ManagedByKind.FILE


def _device(
    uow: MetadataUnitOfWork, d: StoredDevice, owner: str, unannotated: bool
) -> tuple[bool, list[StoredInterface]]:
    """Decide whether a device is exported and which of its interfaces are.

    Args:
        uow: The open unit of work.
        d: The device.
        owner: The ``--owner`` filter.
        unannotated: Include interfaces with nothing set.

    Returns:
        tuple[bool, list[StoredInterface]]: Whether the device row is
        written, and its interface rows.

    Raises:
        StorageError: If a read fails or exceeds its bound.
    """
    polled = d.device.admin_state in POLLED
    if not polled and not d.file_managed:
        return False, []  # an ended API-managed device governs no interface
    found = [i for i in device_interfaces(uow, d.device.id) if _listed(i, unannotated)]
    governed = any(i.managed_by.kind is ManagedByKind.FILE for i in found)
    if not polled and not governed:
        return False, []
    rows = [StoredInterface(i, d.device.name, tag_names(uow, i.tags)) for i in found
            if keeps(owner, i.managed_by)]  # fmt: skip
    return keeps(owner, d.managed_by), rows


def _observed(uow: MetadataUnitOfWork, devices: Sequence[StoredDevice]
              ) -> dict[DeviceId, dict[str, str | None]]:  # fmt: skip
    """Read what the devices report of their hardware: one read for each 1,000 (E.46).

    Args:
        uow: The open unit of work.
        devices: The exported devices: at most 5,000 (E.26).

    Returns:
        dict[DeviceId, dict[str, str | None]]: ``observed_vendor``, ``observed_pid``,
        ``observed_serial_number``, and the model that vakr recognizes from the catalog,
        read once (``observed_catalog_entry_hid``, ``observed_model``; E.49 #1), of each device.

    Raises:
        StorageError: If the store cannot be read.
    """
    ids = [d.device.id for d in devices]
    stored, index = stored_sets(uow, ids, HARDWARE_SETS), ModelIndex(uow.model_catalog.load())
    found: dict[DeviceId, dict[str, str | None]] = {}
    for device_id in ids:
        seen = device_hardware(stored.get(device_id, {}))
        i, model = seen.identity, recognized(index, seen).entry
        found[device_id] = {"observed_vendor": maker(seen, index).name, "observed_pid": i.pid,
                            "observed_serial_number": i.serial_number,
                            "observed_catalog_entry_hid": str(model.hid) if model else None,
                            "observed_model": model_label(model.model_name, model.pid)
                            if model else None}  # fmt: skip
    return found


def load_export(uow: MetadataUnitOfWork, owner: str, *, unannotated: bool = False) -> ExportSet:
    """Read and order everything one export lists.

    Args:
        uow: The open unit of work.
        owner: ``all``, ``file``, or ``api``.
        unannotated: Also list interfaces with nothing set.

    Returns:
        ExportSet: Sites, devices, and interfaces in export order.

    Raises:
        ExportError: If there are more than 5,000 devices or 20,000
            interface rows (E.26).
        StorageError: If a read fails or exceeds its bound.
    """
    stored_sites = all_sites(uow)
    tree = RegionTree(all_regions(uow))
    names = SiteNames(tree, stored_sites)
    regions = sorted((r for r in tree.regions if keeps(owner, r.managed_by) and not r.retired),
                     key=lambda r: (tree.names(r.id), str(r.id)))  # fmt: skip
    sites = sorted((s for s in stored_sites if keeps(owner, s.managed_by) and not s.retired),
                   key=lambda s: (s.name, str(s.id)))  # fmt: skip
    devices: list[StoredDevice] = []
    interfaces: list[StoredInterface] = []
    for d in sorted(all_devices(uow), key=lambda d: (d.name, str(d.id))):
        stored = StoredDevice(d, names.write(d.site_id),
                              tag_names(uow, d.tags), group_names(uow, d.groups))  # fmt: skip
        listed, rows = _device(uow, stored, owner, unannotated)
        devices.extend([stored] if listed else [])
        interfaces.extend(sorted(rows, key=lambda i: (i.interface.if_name, str(i.interface.id))))
        if len(devices) > MAX_DEVICES or len(interfaces) > MAX_ANNOTATIONS:
            why = f"more than {MAX_DEVICES} devices or {MAX_ANNOTATIONS} interfaces"
            raise ExportError(f"{why}; one import file holds no more (E.26); narrow with --owner")
    return ExportSet(owner, tuple(sites), tuple(devices), tuple(interfaces), tuple(regions),
                     RegionNames(tree), _observed(uow, devices))  # fmt: skip
