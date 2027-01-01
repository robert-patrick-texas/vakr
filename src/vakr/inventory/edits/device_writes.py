"""The shared steps of every device write: check, store, audit (E.37, META-008, META-009, SEC-018).

``DeviceEditor`` writes one device per unit of work; ``DeviceBulkEditor``
moves or retires up to 500 in one. Both store a device through these
functions, so a change is checked, written, and audited the same way
whichever path made it (one set of rules, E.37 decision 1):

- ``checked`` runs the file's checks and the API-side conflicts on the
  device as the edit leaves it, and refuses the edit by field;
- ``store_change`` writes the merged record with its ``device.update`` event;
- ``store_retire`` retires the device, the soft delete (META-009), with
  its ``device.retire`` event;
- ``require_not_retired`` keeps a state change from taking up a retired
  device, for a caller who is not an admin (ADR-040).

After a write moves a device to a site, the site is read again by UUID
inside the write transaction, which sees every committed change: a site an
admin retired in the meantime refuses the move, so a retired site never
holds a device (E.37 decision 14; ``vakr.inventory.writes``).

Dependencies:
    vakr.inventory.edits: Checks and records.
    vakr.inventory.catalog: Tags and groups by name.

Safety:
    Names a credential only (SEC-001). Runs inside the caller's unit of work.

Example:
    >>> sorted(Author.__slots__)
    ['actor', 'now', 'request_id']
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime

from vakr.domain.enums import AdminState
from vakr.domain.ids import DeviceId
from vakr.domain.inventory import Device
from vakr.domain.ownership import API_MANAGED
from vakr.inventory.catalog import ensure_groups, ensure_tags
from vakr.inventory.collectors import OFF, OFF_EVERYWHERE, choices_of, off_everywhere
from vakr.inventory.edits.checks import device_findings
from vakr.inventory.edits.records import FROM_VAKR, DeviceRecord, audit
from vakr.inventory.errors import InventoryError, Issue
from vakr.inventory.model import DeviceEntry
from vakr.inventory.placing import Placed
from vakr.inventory.reads import all_devices, expected_collectors
from vakr.inventory.snapshot import StoredDevice, stored_device
from vakr.inventory.validate import Checks
from vakr.inventory.writes import retired_meanwhile
from vakr.ports.metadata import MetadataUnitOfWork


@dataclass(frozen=True, slots=True)
class Author:
    """Who makes a change, through which request, and when (SEC-018).

    Attributes:
        actor: A username, ``local:<account>``, or ``cli:<login>``.
        request_id: The API request, if any.
        now: The time of the change (UTC).
    """

    actor: str
    request_id: str | None
    now: datetime


def record_of(
    uow: MetadataUnitOfWork, base: Device, entry: DeviceEntry, now: datetime, places: Placed
) -> Device:
    """Return ``base`` with every field the entry sets, as ``inventory apply`` writes them.

    Args:
        uow: The open unit of work.
        base: A new or stored device.
        entry: The checked fields.
        now: The edit time (UTC).
        places: The stored sites and collectors.

    Returns:
        Device: The record to write.

    Raises:
        DuplicateError: If another writer created the same tag or group first.
    """
    # Where a source decides the site, it stays, also when it is retired (E.43).
    site_id = base.site_id if base.managed_by.is_source else places.site_names.read(entry.site)
    return replace(
        base, name=entry.name, poll_address=entry.address, address_family=entry.address_family,
        site_id=site_id, own_admin_state=entry.admin_state,
        poll_interval_s=entry.interval_s, discovery_interval_s=entry.discovery_interval_s,
        reachability=entry.reachability, credential_ref=entry.credential, comment=entry.comment,
        tags=ensure_tags(uow, entry.tags, API_MANAGED, FROM_VAKR),
        groups=ensure_groups(uow, entry.groups, API_MANAGED, FROM_VAKR),
        collector_choices=choices_of(base.collector_choices, entry, places.collectors, now),
        updated_at=max(now, base.updated_at),
    )  # fmt: skip


def checked(uow: MetadataUnitOfWork, entry: DeviceEntry, self_id: DeviceId | None,
            checks: Checks, places: Placed, *,
            site_decided: bool = False) -> list[Issue]:  # fmt: skip
    """Run every check of one device edit; refuse the edit on any problem.

    Args:
        uow: The open unit of work.
        entry: The device as the edit would leave it.
        self_id: The device being changed, or ``None``.
        checks: Credential names and target guardrails.
        places: The stored regions and sites.
        site_decided: An inventory source decides the site, so this edit can't change it.

    Returns:
        list[Issue]: The warnings.

    Raises:
        InventoryError: Listing every problem by field (422 in the API).
    """
    problems, warnings = device_findings(entry, all_devices(uow), places, checks, self_id,
                                         site_decided=site_decided)  # fmt: skip
    if problems:
        raise InventoryError("device", problems)
    return warnings


def require_open_site(uow: MetadataUnitOfWork, device: Device) -> None:
    """Refuse a write that put a device at a site retired since the checks read it (E.37).

    The site is read by the UUID the device was stored with, not by name: a
    rename and a retirement in one change would hide it from a name lookup.

    Args:
        uow: The unit of work, after its first write.
        device: The device as stored by this write.

    Returns:
        None

    Raises:
        InventoryError: At ``site`` when that site is retired now.
    """
    if why := retired_meanwhile(uow, device.site_id):
        raise InventoryError("device", [Issue("site", why)])


def require_polled(uow: MetadataUnitOfWork, devices: Sequence[Device]) -> None:
    """Refuse choices that leave a device Off everywhere, as a collector was retired meanwhile.

    The checks read the collectors before the write took the lock (MPOS-012).

    Args:
        uow: The unit of work, after its writes.
        devices: The devices as they are stored now.

    Returns:
        None

    Raises:
        InventoryError: At ``collectors_off`` when no collector in use polls one of them.
    """
    living = expected_collectors(uow)
    if living and any(off_everywhere(d, living) for d in devices):
        raise InventoryError("device", [Issue(OFF, OFF_EVERYWHERE)])


def store_change(
    uow: MetadataUnitOfWork, stored: StoredDevice, entry: DeviceEntry, details: tuple[str, ...],
    author: Author, *, places: Placed, version: int | None, warnings: tuple[Issue, ...] = (),
) -> DeviceRecord:  # fmt: skip
    """Write a checked change of a stored device and its ``device.update`` event.

    Args:
        uow: The open unit of work.
        stored: The device as read, with its names.
        entry: The device as the change leaves it, already checked.
        details: The change lines (``vakr.inventory.plan.device_diff``).
        author: Who changes it, and when.
        places: The stored sites and collectors.
        version: The version the change is based on; ``None`` is the stored one.
        warnings: Advice the checks gave.

    Returns:
        DeviceRecord: The device one version later.

    Raises:
        ConflictError: Someone changed it since ``version`` (409).
        InventoryError: Its new site was retired meanwhile (422).
    """
    device = stored.device
    base = replace(device, version=device.version if version is None else version)
    new = uow.devices.update(record_of(uow, base, entry, author.now, places), writer=API_MANAGED)
    if new.site_id != device.site_id:
        require_open_site(uow, new)
    audit(uow, new.updated_at, author.actor, "device.update", ("device", new.id),
          f"{device.name}: {'; '.join(details)}", author.request_id)  # fmt: skip
    return DeviceRecord(stored_device(uow, new, places.site_names, places.collectors), details,
                        (*warnings, *_held(device, new)))  # fmt: skip


def require_not_retired(found: Sequence[Device], *, many: bool = True) -> None:
    """Refuse a state change of a retired device: only an admin takes one up again (ADR-040).

    Args:
        found: The devices the change names, in request order.
        many: Name each problem by position (``devices[n]``), as a bulk change does.

    Returns:
        None

    Raises:
        InventoryError: At ``devices[n].admin_state``, or ``admin_state`` (422).
    """
    problems = [Issue(f"devices[{n}].admin_state" if many else "admin_state",
                      f"{d.name} is retired; an admin takes it up again")
                for n, d in enumerate(found) if d.admin_state is AdminState.RETIRED]  # fmt: skip
    if problems:
        raise InventoryError("state", problems)


def _held(was: Device, now: Device) -> tuple[Issue, ...]:
    """Say that a saved state is held back, because the source's is stricter (META-021).

    Maintenance in vakr's own layer always gives the Maintenance mark, so the
    note says that it holds (E.45 #1).

    Args:
        was: The device before the edit.
        now: The device after it.

    Returns:
        tuple[Issue, ...]: One note at ``admin_state``, or none.

    Raises:
        None
    """
    if now.own_admin_state in (was.own_admin_state, now.admin_state):
        return ()
    stays = f"the device stays {now.admin_state.value}, as {now.managed_by.label} says"
    if now.own_admin_state is AdminState.MAINTENANCE and now.in_maintenance:
        return (Issue("admin_state", f"saved: it has the Maintenance mark, but {stays}"),)
    return (Issue("admin_state", f"saved, but {stays}"),)


def store_retire(uow: MetadataUnitOfWork, device: Device, author: Author, *,
                 places: Placed, version: int | None) -> DeviceRecord:  # fmt: skip
    """Retire a device that is not retired yet, with its ``device.retire`` event (META-009).

    Args:
        uow: The open unit of work.
        device: The device as read.
        author: Who retires it, and when.
        places: The stored sites and collectors.
        version: The version the delete is based on; ``None`` is the stored one.

    Returns:
        DeviceRecord: The retired device.

    Raises:
        ConflictError: Someone changed it since ``version`` (409).
    """
    at = max(author.now, device.updated_at)
    new = uow.devices.set_admin_state(
        device.id, AdminState.RETIRED, writer=API_MANAGED, at=at,
        expected_version=device.version if version is None else version)  # fmt: skip
    detail = f"admin_state: {device.admin_state.value} -> retired"
    audit(uow, at, author.actor, "device.retire", ("device", device.id),
          f"{device.name}: {detail}", author.request_id)  # fmt: skip
    return DeviceRecord(stored_device(uow, new, places.site_names, places.collectors), (detail,))
