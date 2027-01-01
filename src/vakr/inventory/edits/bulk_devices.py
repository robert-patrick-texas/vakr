"""The devices that a bulk change names: found, allowed, and each checked as its own edit would be.

``vakr.inventory.edits.device_bulk`` uses these for every bulk change. A
field that the owner of a device decides refuses the whole change
(``vakr.inventory.decided``), and so does any problem of one device, named by
its position (``devices[n].credential``).

Dependencies:
    vakr.inventory.edits: Fields, checks, the refusal of a managed field.
    vakr.inventory.decided: What the owner of a device decides.

Safety:
    Bounded: at most ``MAX_BULK_DEVICES`` devices. Reads only.

Example:
    >>> MAX_BULK_DEVICES
    500
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from vakr.domain.errors import NotFoundError, ValidationError
from vakr.domain.ids import DeviceId
from vakr.domain.inventory import Device
from vakr.inventory.decided import closed
from vakr.inventory.edits.bulk import MAX_BULK_INTERFACES
from vakr.inventory.edits.checks import device_findings
from vakr.inventory.edits.device_fields import device_table, parse_device
from vakr.inventory.edits.fields import over
from vakr.inventory.edits.ownership import FileManagedError
from vakr.inventory.errors import InventoryError, Issue
from vakr.inventory.model import DeviceEntry
from vakr.inventory.places import SiteNames
from vakr.inventory.placing import Placed
from vakr.inventory.plan import device_diff
from vakr.inventory.reads import all_devices
from vakr.inventory.snapshot import StoredDevice, stored_device
from vakr.inventory.upstream import Upstream, way_out
from vakr.inventory.validate import Checks
from vakr.ports.metadata import MetadataUnitOfWork

MAX_BULK_DEVICES = MAX_BULK_INTERFACES
"""Devices one move or retirement may name: the largest list page, as for bulk tags (E.19, E.37)."""

type Move = tuple[StoredDevice, DeviceEntry, tuple[str, ...]]
"""A device as read, as the move leaves it, and the change lines."""


@dataclass(frozen=True, slots=True)
class BulkOutcome:
    """What a bulk change did.

    Attributes:
        changed: Devices that changed, in request order.
        unchanged: Devices that already had the result.
    """

    changed: tuple[DeviceId, ...]
    unchanged: tuple[DeviceId, ...]


def found_devices(uow: MetadataUnitOfWork, device_ids: Sequence[DeviceId],
                  upstream: Upstream | None, *fields: str) -> list[Device]:  # fmt: skip
    """Check the selection's bounds and read every device it names.

    Args:
        uow: The open unit of work.
        device_ids: The selection.
        upstream: The inventory source, if there is one.
        *fields: What the change is about, as an edit names it: the owner may decide it.

    Returns:
        list[Device]: The devices, in request order.

    Raises:
        ValidationError: Fewer than 1 or more than ``MAX_BULK_DEVICES``, or a repeat (422).
        NotFoundError: A device does not exist (404).
        FileManagedError: A file or hirdir decides the field of some (409), listing ``devices[n]``.
    """
    if not 1 <= len(device_ids) <= MAX_BULK_DEVICES:
        raise ValidationError(f"name 1 to {MAX_BULK_DEVICES} devices", field="devices")
    if len(set(device_ids)) != len(device_ids):
        raise ValidationError("a device is named twice", field="devices")
    found = []
    for device_id in device_ids:
        device = uow.devices.get(device_id)
        if device is None:
            raise NotFoundError("device", device_id)
        found.append(device)
    owned = [(n, d) for n, d in enumerate(found) if closed("device", d.managed_by, fields)]
    if owned:
        first = owned[0][1]
        name = first.name + (f" and {len(owned) - 1} more" if len(owned) > 1 else "")
        raise FileManagedError("device", name, first.managed_by,
                               [f"devices[{n}]" for n, _ in owned],
                               way_out(upstream, first))  # fmt: skip
    return found


def require_site(sites: SiteNames, site: str | None) -> None:
    """Refuse a move to a site that does not exist, is retired, or is not the only one named so.

    Args:
        sites: The names of the stored sites.
        site: A reference to the site, or ``None`` for no site.

    Returns:
        None

    Raises:
        InventoryError: At ``site`` (422).
    """
    if why := sites.problem(site):
        raise InventoryError("move", [Issue("site", why)])


def planned(
    uow: MetadataUnitOfWork, found: list[Device],
    change: Callable[[StoredDevice], Mapping[str, Any]], checks: Checks, places: Placed,
    action: str,
) -> tuple[list[Move], list[DeviceId]]:  # fmt: skip
    """Check every device as its own edit would be; collect each problem by position.

    Args:
        uow: The open unit of work.
        found: The devices, in request order.
        change: Returns what changes of one device, such as ``{"site": None}``.
        checks: Credential names and target guardrails.
        places: The stored regions and sites.
        action: Such as ``move``, which starts each problem's message.

    Returns:
        tuple[list[Move], list[DeviceId]]: The changes, and the devices that have the value already.

    Raises:
        InventoryError: Every problem, at ``devices[n].<field>`` (422).
    """
    devices = all_devices(uow)
    moves: list[Move] = []
    same: list[DeviceId] = []
    problems: list[Issue] = []
    for n, device in enumerate(found):
        stored = stored_device(uow, device, places.site_names, places.collectors)
        table = device_table(stored)
        try:
            new = change(stored)
            if all(table[key] == value for key, value in new.items()):
                same.append(device.id)
                continue
            entry = parse_device(over(table, new))
        except InventoryError as exc:
            problems += [Issue(f"devices[{n}].{i.path}", i.reason) for i in exc.issues]
            continue
        bad, _ = device_findings(entry, devices, places, checks, device.id,
                                 site_decided=device.managed_by.is_source)  # fmt: skip
        problems += [Issue(f"devices[{n}].{i.path}", i.reason) for i in bad]
        moves.append((stored, entry, device_diff(entry, stored)))
    if problems:
        raise InventoryError(action, problems)
    return moves, same
