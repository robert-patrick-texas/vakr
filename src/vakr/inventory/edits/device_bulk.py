"""``DeviceBulkEditor``: move, set the state of, or retire many devices at once (E.37, E.44).

The device list's selection in the web UI, three API endpoints, and
``vakr device state`` use it: standalone-mode features (2026-11-26).

- ``move`` gives 1 to 500 devices one site, or no site, in one unit of
  work. The site must exist and not be retired. Each device is checked
  with the rules its own edit would meet, and any problem refuses the
  whole change, named by its position (``devices[n].credential``).
- ``set_state`` gives 1 to 500 devices of any source vakr's own state:
  Active (``enabled``), Maintenance, Ping or Disabled, with the checks of a
  move (E.44, ADR-040). Only an admin takes up a retired device again.
- ``retire`` retires 1 to 500 devices: the soft delete (META-009).

None carries a version, for the reason E.37 gives bulk tags: a move or a
state changes one field and merges over the stored record, and retiring
twice is the same as once. In a move or a retirement, a device that a file
or hirdir manages refuses the whole change (409 ``managed_by_file``,
``devices[n]``). Each device that changes gets its own audit event.

Dependencies:
    vakr.inventory.edits: Fields, checks, ownership, records, the shared device writes.

Safety:
    Bounded: at most ``MAX_BULK_DEVICES`` devices. The API calls it in a worker thread.

Example:
    >>> MAX_BULK_DEVICES
    500
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from vakr.domain.enums import AdminState, ManagedByKind
from vakr.domain.errors import NotFoundError, ValidationError
from vakr.domain.ids import DeviceId
from vakr.domain.inventory import Device
from vakr.inventory.edits.bulk import MAX_BULK_INTERFACES
from vakr.inventory.edits.checks import device_findings
from vakr.inventory.edits.device_fields import device_table, parse_device
from vakr.inventory.edits.device_writes import (
    Author,
    require_not_retired,
    store_change,
    store_retire,
)
from vakr.inventory.edits.devices import ChecksSource
from vakr.inventory.edits.fields import over
from vakr.inventory.edits.ownership import FileManagedError
from vakr.inventory.edits.records import stored_device, stored_places
from vakr.inventory.errors import InventoryError, Issue
from vakr.inventory.model import DeviceEntry
from vakr.inventory.places import SiteNames, load_site_names
from vakr.inventory.placing import Placed
from vakr.inventory.plan import device_diff
from vakr.inventory.reads import all_devices
from vakr.inventory.snapshot import StoredDevice
from vakr.inventory.upstream import Upstream, way_out
from vakr.inventory.validate import Checks
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWork, MetadataUnitOfWorkFactory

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


def _found(uow: MetadataUnitOfWork, device_ids: Sequence[DeviceId], upstream: Upstream | None,
           *, any_owner: bool = False) -> list[Device]:  # fmt: skip
    """Check the selection's bounds and read every device it names.

    Args:
        uow: The open unit of work.
        device_ids: The selection.
        upstream: The inventory source, if there is one.
        any_owner: Take devices of every owner: a change of vakr's own state (ADR-040).

    Returns:
        list[Device]: The devices, in request order.

    Raises:
        ValidationError: Fewer than 1 or more than ``MAX_BULK_DEVICES``, or a repeat (422).
        NotFoundError: A device does not exist (404).
        FileManagedError: A file or hirdir manages some of them (409), listing ``devices[n]``.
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
    owned = [(n, d) for n, d in enumerate(found)
             if d.managed_by.kind is not ManagedByKind.API and not any_owner]  # fmt: skip
    if owned:
        first = owned[0][1]
        name = first.name + (f" and {len(owned) - 1} more" if len(owned) > 1 else "")
        raise FileManagedError("device", name, first.managed_by,
                               [f"devices[{n}]" for n, _ in owned],
                               way_out(upstream, first))  # fmt: skip
    return found


def _require_site(sites: SiteNames, site: str | None) -> None:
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


def _moves(uow: MetadataUnitOfWork, found: list[Device], change: dict[str, Any], checks: Checks,
           places: Placed, action: str) -> tuple[list[Move], list[DeviceId]]:  # fmt: skip
    """Check every device as its own edit would be; collect each problem by position.

    Args:
        uow: The open unit of work.
        found: The devices, in request order.
        change: The one ``[[devices]]`` key that changes, such as ``{"site": None}``.
        checks: Credential names and target guardrails.
        places: The stored regions and sites.
        action: ``move`` or ``state``, which starts each problem's message.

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
        stored = stored_device(uow, device, places.site_names)
        table = device_table(stored)
        if all(table[key] == value for key, value in change.items()):
            same.append(device.id)
            continue
        try:
            entry = parse_device(over(table, change))
        except InventoryError as exc:
            problems += [Issue(f"devices[{n}].{i.path}", i.reason) for i in exc.issues]
            continue
        bad, _ = device_findings(entry, devices, places, checks, device.id)
        problems += [Issue(f"devices[{n}].{i.path}", i.reason) for i in bad]
        moves.append((stored, entry, device_diff(entry, stored)))
    if problems:
        raise InventoryError(action, problems)
    return moves, same


class DeviceBulkEditor:
    """Moves and retirements of many devices in one unit of work."""

    def __init__(self, metadata: MetadataUnitOfWorkFactory, clock: Clock, checks: ChecksSource,
                 upstream: Upstream | None = None) -> None:  # fmt: skip
        """Bind the editor.

        Args:
            metadata: Opens metadata units of work.
            clock: Time source for ``updated_at`` and the audit events.
            checks: Returns credential names and target guardrails when called.
            upstream: The inventory source, if there is one (E.43).

        Returns:
            None

        Raises:
            None
        """
        self._metadata = metadata
        self._clock = clock
        self._checks = checks
        self._upstream = upstream

    def move(self, device_ids: Sequence[DeviceId], site: str | None, *, actor: str,
             request_id: str | None = None) -> BulkOutcome:  # fmt: skip
        """Give every named device one site, or none; all or nothing.

        Args:
            device_ids: 1 to ``MAX_BULK_DEVICES`` distinct devices, retired ones allowed.
            site: A reference to a site in use, or ``None`` for no site.
            actor: Who moves them.
            request_id: The API request, if any.

        Returns:
            BulkOutcome: Which devices moved and which were there already.

        Raises:
            ValidationError: Too few or too many devices, or a repeat (422).
            NotFoundError: A device does not exist (404).
            FileManagedError: ``inventory.toml`` manages some of them (409).
            InventoryError: The site, or any device's check, by field (422).
        """
        author = Author(actor, request_id, self._clock.now_utc())
        with self._metadata() as uow:
            found = _found(uow, device_ids, self._upstream)
            places = stored_places(uow)
            sites = places.site_names
            _require_site(sites, site)
            moves, same = _moves(uow, found, {"site": sites.same(site)}, self._checks(), places,
                                 "move")  # fmt: skip
            for stored, entry, details in moves:
                store_change(uow, stored, entry, details, author, sites=sites, version=None)
            uow.commit()
        return BulkOutcome(tuple(m[0].device.id for m in moves), tuple(same))

    def set_state(self, device_ids: Sequence[DeviceId], state: AdminState, *, actor: str,
                  request_id: str | None = None, restore: bool = True) -> BulkOutcome:  # fmt: skip
        """Give every named device vakr's own state, whatever its source; all or nothing (E.44).

        Args:
            device_ids: 1 to ``MAX_BULK_DEVICES`` distinct devices.
            state: Any state but ``retired``: retiring is its own action.
            actor: Who sets it.
            request_id: The API request, if any.
            restore: Whether the caller may take up a retired device again: an admin.

        Returns:
            BulkOutcome: Which devices changed and which had the state already.

        Raises:
            ValidationError: ``retired``, too few or too many devices, or a repeat (422).
            NotFoundError: A device does not exist (404).
            InventoryError: Any device's check, or a retired one without ``restore`` (422).
        """
        if state is AdminState.RETIRED:
            raise ValidationError("retire devices with their own action", field="admin_state")
        author = Author(actor, request_id, self._clock.now_utc())
        with self._metadata() as uow:
            found = _found(uow, device_ids, self._upstream, any_owner=True)
            if not restore:
                require_not_retired(found)
            places = stored_places(uow)
            changes, same = _moves(uow, found, {"admin_state": state.value}, self._checks(),
                                   places, "state")  # fmt: skip
            for stored, entry, details in changes:
                store_change(uow, stored, entry, details, author, sites=places.site_names,
                             version=None)  # fmt: skip
            uow.commit()
        return BulkOutcome(tuple(c[0].device.id for c in changes), tuple(same))

    def retire(self, device_ids: Sequence[DeviceId], *, actor: str, request_id: str | None = None
               ) -> BulkOutcome:  # fmt: skip
        """Retire every named device: the soft delete (META-009); all or nothing.

        Args:
            device_ids: 1 to ``MAX_BULK_DEVICES`` distinct devices.
            actor: Who retires them.
            request_id: The API request, if any.

        Returns:
            BulkOutcome: Which devices were retired and which were retired already.

        Raises:
            ValidationError: Too few or too many devices, or a repeat (422).
            NotFoundError: A device does not exist (404).
            FileManagedError: ``inventory.toml`` manages some of them (409).
        """
        author = Author(actor, request_id, self._clock.now_utc())
        with self._metadata() as uow:
            found = _found(uow, device_ids, self._upstream)
            changed = [d.id for d in found if d.admin_state is not AdminState.RETIRED]
            sites = load_site_names(uow)
            for device in found:
                if device.admin_state is not AdminState.RETIRED:
                    store_retire(uow, device, author, sites=sites, version=None)
            uow.commit()
        return BulkOutcome(tuple(changed), tuple(d.id for d in found if d.id not in changed))
