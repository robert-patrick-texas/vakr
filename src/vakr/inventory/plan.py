"""The deterministic dry-run diff between ``inventory.toml`` and storage (META-010, CFG-010).

A plan lists, in a fixed order (regions and sites by path, then devices and
interfaces by name), what applying the file would do:

- ``create`` a region, site or device the file declares and storage lacks;
- ``update`` one whose stored fields differ, naming each field. A parent, a
  region and a site are compared by identity (``placing``), because the same
  text can mean another record after the apply;
- ``disable`` a file-managed device the file no longer declares: it stops
  being polled and keeps all history (11.2, META-009); nothing is deleted;
- ``update`` a claimed interface whose annotation changed, or ``release``
  one whose annotation left the file, returning it to API management.

Annotations that cannot apply yet are listed as *waiting*: the interface is
not discovered, or it is still API-managed and needs ``vakr interface
claim`` (E.19). So is a choice for a collector that vakr does not know yet
(E.88). The same file and storage always give the same plan, and applying it
twice changes nothing the second time (CFG-011).

Dependencies:
    vakr.inventory.ownership, snapshot: Which records entries manage.
    vakr.inventory.plan_model, plan_interfaces: Plan records; interface planning.

Safety:
    Pure: the plan is computed from a snapshot.

Example:
    >>> from vakr.inventory.model import InventoryFile
    >>> from vakr.inventory.snapshot import EMPTY
    >>> make_plan(InventoryFile("inventory.toml"), EMPTY).summary
    'no changes'
"""

from collections.abc import Sequence

from vakr.domain.enums import AdminState
from vakr.domain.source import POLLED
from vakr.inventory.model import (
    FILE_OWNER,
    DeviceEntry,
    InventoryFile,
    RegionEntry,
    SiteEntry,
)
from vakr.inventory.ownership import match_device
from vakr.inventory.placing import Placed, place
from vakr.inventory.plan_interfaces import interface_changes
from vakr.inventory.plan_model import Action, Change, InventoryPlan, diff
from vakr.inventory.snapshot import Snapshot, StoredDevice

__all__ = [
    "Action", "Change", "InventoryPlan", "device_diff", "device_pairs", "make_plan",
    "region_changes", "site_changes",
]  # fmt: skip


def region_changes(entries: Sequence[RegionEntry], placed: Placed) -> tuple[list[Change], int]:
    """Plan region creates and updates, parents before the regions inside them.

    Args:
        entries: The region entries of a file or an import.
        placed: Where each one is.

    Returns:
        tuple[list[Change], int]: Changes and the unchanged count.

    Raises:
        None
    """
    changes, same = [], 0
    for entry in sorted(entries, key=lambda e: placed.path(placed.regions[e.at].record)):
        spot = placed.regions[entry.at]
        new, now = spot.record, spot.stored
        title = placed.title(new)
        if now is None:
            parent = placed.region_text(new.parent_id)
            where = (f"in {parent}" if parent else "at the top",)
            changes.append(Change(Action.CREATE, "region", title, None, where, entry))
            continue
        found = diff([("name", now.name, new.name), ("code", now.code, new.code),
                      ("parent", *placed.moved(now.parent_id, new.parent_id)),
                      ("description", now.description, new.description)])  # fmt: skip
        if found:
            changes.append(Change(Action.UPDATE, "region", title, now.id, found, entry))
        same += not found
    return changes, same


def site_changes(entries: Sequence[SiteEntry], placed: Placed) -> tuple[list[Change], int]:
    """Plan site creates and updates.

    Args:
        entries: The site entries of a file or an import.
        placed: Where each one is.

    Returns:
        tuple[list[Change], int]: Changes and the unchanged count.

    Raises:
        None
    """
    changes, same = [], 0
    for entry in sorted(entries, key=lambda e: placed.path(placed.sites[e.at].record)):
        spot = placed.sites[entry.at]
        new, now = spot.record, spot.stored
        title = placed.title(new)
        if now is None:
            region = placed.region_text(new.region_id)
            code = f"code {new.code}" if new.code else "no code"
            details = (code, *((f"region {region}",) if region else ()))
            changes.append(Change(Action.CREATE, "site", title, None, details, entry))
            continue
        found = diff([("name", now.name, new.name), ("code", now.code, new.code),
                      ("region", *placed.moved(now.region_id, new.region_id)),
                      ("time_zone", now.time_zone, new.time_zone),
                      ("description", now.description, new.description)])  # fmt: skip
        if found:
            changes.append(Change(Action.UPDATE, "site", title, now.id, found, entry))
        same += not found
    return changes, same


def device_pairs(entry: DeviceEntry, stored: StoredDevice, *, said: bool = False
                 ) -> list[tuple[str, object, object]]:  # fmt: skip
    """Pair each device field's stored value with the entry's; labels are entry field names.

    Args:
        entry: The file or import entry.
        stored: The stored device.
        said: Compare the state with the source layer, which ``inventory.toml`` writes
            (E.45 #2); else with vakr's own, which an edit or an import writes.

    Returns:
        list[tuple[str, object, object]]: ``(field, stored, wanted)`` in a fixed order.

    Raises:
        None
    """
    d = stored.device
    held = d.from_source.admin_state if said else d.own_admin_state
    return [
        ("name", d.name, entry.name), ("address", d.poll_address, entry.address),
        ("site", stored.site, entry.site), ("credential", d.credential_ref, entry.credential),
        ("tags", stored.tags, entry.tags), ("groups", stored.groups, entry.groups),
        ("admin_state", held and held.value, entry.admin_state.value),
        ("interval_s", d.poll_interval_s, entry.interval_s),
        ("discovery_interval_s", d.discovery_interval_s, entry.discovery_interval_s),
        ("reachability", d.reachability, entry.reachability),
        ("address_family", d.address_family, entry.address_family),
        ("collectors_off", stored.collectors_off, entry.collectors_off),
        ("collectors_ping_only", stored.collectors_ping_only, entry.collectors_ping_only),
        ("comment", d.comment, entry.comment),
    ]  # fmt: skip


def device_diff(entry: DeviceEntry, stored: StoredDevice, *, said: bool = False
                ) -> tuple[str, ...]:  # fmt: skip
    """List the fields in which a stored device differs from its entry.

    Args:
        entry: The file entry.
        stored: The stored device.
        said: Compare the state with the source layer (``device_pairs``).

    Returns:
        tuple[str, ...]: Changed fields; empty when they match.

    Raises:
        None
    """
    return diff(device_pairs(entry, stored, said=said))


def _device_changes(
    inv: InventoryFile, snapshot: Snapshot, placed: Placed
) -> tuple[list[Change], int]:
    """Plan device creates, updates, and disables.

    Args:
        inv: The file.
        snapshot: Stored records.
        placed: The site each device names.

    Returns:
        tuple[list[Change], int]: Changes and the unchanged count.

    Raises:
        None
    """
    changes, same, kept = [], 0, set()
    for d in sorted(inv.devices, key=lambda e: e.name):
        stored, _ = match_device(d, snapshot)
        wanted = placed.worded(d, stored)
        if stored is None:
            where = f"{d.address}" + (f" at site {wanted.site}" if d.site else "")
            changes.append(Change(Action.CREATE, "device", d.name, None, (where,), d))
            continue
        kept.add(stored.device.id)
        found = device_diff(wanted, stored, said=True)
        if found:
            changes.append(Change(Action.UPDATE, "device", d.name, stored.device.id, found, d))
        same += not found
    for stored in sorted(snapshot.devices, key=lambda s: s.device.name):
        dev = stored.device
        # The file's own layer, not what counts: a person's stop must not keep it open (E.45 #2).
        said = dev.from_source.admin_state or AdminState.ENABLED
        if stored.file_managed and dev.id not in kept and said in POLLED:
            why = (f"no longer in {inv.source}; polling stops, history is kept",)
            changes.append(Change(Action.DISABLE, "device", dev.name, dev.id, why))
    return changes, same


def make_plan(
    inv: InventoryFile, snapshot: Snapshot, placed: Placed | None = None
) -> InventoryPlan:
    """Compute the plan for a validated file.

    Args:
        inv: The file; it must have passed ``validate``.
        snapshot: Stored records.
        placed: The file laid over the snapshot, when the caller has it.

    Returns:
        InventoryPlan: Changes in apply order and waiting annotations.

    Raises:
        None
    """
    placed = placed or place(inv, snapshot, FILE_OWNER)
    regions, same_regions = region_changes(inv.regions, placed)
    sites, same_sites = site_changes(inv.sites, placed)
    devices, same_devices = _device_changes(inv, snapshot, placed)
    interfaces, waiting, same_ifaces = interface_changes(inv, snapshot)
    unchanged = same_regions + same_sites + same_devices + same_ifaces
    changes = (*regions, *sites, *devices, *interfaces)
    return InventoryPlan(inv.source, changes, (*placed.waiting, *waiting), unchanged)
