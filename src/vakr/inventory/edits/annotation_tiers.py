"""Set the tier of many interfaces of one device at once, audited (META-011, E.45 #20, #21).

``set_tiers`` marks 1 to ``MAX_TIER_INTERFACES`` interfaces of one device High
priority, Primary, Other or Ignored, or clears Ignore, in one unit of work, all
or nothing: the check boxes of a device's page and ``vakr interface tier``.
Clearing Ignore takes the mark away, so the tier is what the description's
keywords give, else Other; a mark that is not Ignored stays (E.45 #21). An
interface that ``inventory.toml`` governs is refused by its place in the
request (META-008), and so is one that carries a circuit when the change would
ignore it (E.45 #19). Each changed interface gets one audit event:
``interface.ignore``, ``interface.unignore`` or ``interface.annotate`` (SEC-018).

Dependencies:
    vakr.inventory.edits: Bounds, ownership, records.
    vakr.inventory.reads: A device's interfaces, read once.

Safety:
    Synchronous: the API calls it in a worker thread. One read of the device's
    interfaces, and at most ``MAX_TIER_INTERFACES`` writes.

Example:
    >>> tier_action(None, InterestClass.IGNORED)
    'interface.ignore'
"""

from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime

from vakr.domain.enums import InterestClass
from vakr.domain.errors import NotFoundError, ValidationError
from vakr.domain.ids import DeviceId, InterfaceId
from vakr.domain.interfaces import IGNORE_REFUSED, Interface
from vakr.domain.ownership import API_MANAGED
from vakr.inventory.edits.bulk import TagOutcome, require_api_managed
from vakr.inventory.edits.records import audit
from vakr.inventory.errors import InventoryError, Issue
from vakr.inventory.plan_model import diff
from vakr.inventory.reads import device_interfaces
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWork, MetadataUnitOfWorkFactory

MAX_TIER_INTERFACES = 1_000
"""Interfaces one tier change may name: more than the largest device in MVP scope (E.45 #20)."""


def tier_action(had: InterestClass | None, mark: InterestClass | None) -> str:
    """Name the audit action of a change of an interface's mark (E.45 #23).

    Args:
        had: The mark before.
        mark: The mark after.

    Returns:
        str: ``interface.ignore``, ``interface.unignore``, or ``interface.annotate``.

    Raises:
        None
    """
    if (had is InterestClass.IGNORED) == (mark is InterestClass.IGNORED):
        return "interface.annotate"
    return "interface.ignore" if mark is InterestClass.IGNORED else "interface.unignore"


def next_mark(had: InterestClass | None, tier: InterestClass | None) -> InterestClass | None:
    """Return the mark after a change: the tier, or for a clear, no mark in place of Ignored.

    Args:
        had: The mark now.
        tier: The tier to set, or ``None`` to clear Ignore (E.45 #21).

    Returns:
        InterestClass | None: The new mark.

    Raises:
        None
    """
    if tier is not None:
        return tier
    return None if had is InterestClass.IGNORED else had


def set_tiers(metadata: MetadataUnitOfWorkFactory, clock: Clock, device_id: DeviceId,
              interface_ids: Sequence[InterfaceId], tier: InterestClass | None, *, actor: str,
              request_id: str | None = None) -> TagOutcome:  # fmt: skip
    """Set or clear the tier of interfaces of one device, all or nothing (E.45 #20).

    Args:
        metadata: Opens metadata units of work.
        clock: Time source for ``updated_at`` and the audit events.
        device_id: The device.
        interface_ids: 1 to ``MAX_TIER_INTERFACES`` distinct interfaces of it.
        tier: The tier to set, or ``None`` to clear Ignore.
        actor: Who changes them.
        request_id: The API request, if any.

    Returns:
        TagOutcome: Which interfaces changed, and which had the result already.

    Raises:
        ValidationError: Too many or too few interfaces, or one named twice (422).
        NotFoundError: The device, or an interface of it, does not exist (404).
        FileManagedError: ``inventory.toml`` governs some of them (409).
        InventoryError: The change would ignore an interface with a circuit (422).
    """
    if not 1 <= len(interface_ids) <= MAX_TIER_INTERFACES:
        raise ValidationError(f"name 1 to {MAX_TIER_INTERFACES} interfaces", field="interfaces")
    if len(set(interface_ids)) != len(interface_ids):
        raise ValidationError("an interface is named twice", field="interfaces")
    with metadata() as uow:
        device = uow.devices.get(device_id)
        if device is None:
            raise NotFoundError("device", device_id)
        mine = {i.id: i for i in device_interfaces(uow, device_id)}
        found = [_of(mine, i) for i in interface_ids]
        require_api_managed(uow, found)
        _refuse_circuits(device.name, found, tier)
        changed, same = [], []
        for iface in found:
            mark = next_mark(iface.annotation.interest, tier)
            if mark == iface.annotation.interest:
                same.append(iface.id)
                continue
            _write(uow, clock.now_utc(), f"{device.name} {_name(iface)}", iface, mark,
                   (actor, request_id))  # fmt: skip
            changed.append(iface.id)
        uow.commit()
    return TagOutcome(tuple(changed), tuple(same))


def _of(mine: dict[InterfaceId, Interface], interface_id: InterfaceId) -> Interface:
    """Return an interface of the device.

    Args:
        mine: The device's interfaces by ID.
        interface_id: The interface.

    Returns:
        Interface: It.

    Raises:
        NotFoundError: If the device has no such interface.
    """
    if (iface := mine.get(interface_id)) is None:
        raise NotFoundError("interface", interface_id)
    return iface


def _name(iface: Interface) -> str:
    """Name an interface as operators do.

    Args:
        iface: The interface.

    Returns:
        str: ``ifName``, else ``ifDescr``.

    Raises:
        None
    """
    return iface.if_name or iface.if_descr


def _refuse_circuits(device: str, found: Sequence[Interface], tier: InterestClass | None) -> None:
    """Refuse to ignore an interface that carries a circuit, naming each one (E.45 #19).

    Args:
        device: The device's name.
        found: The interfaces, in request order.
        tier: The tier the change sets.

    Returns:
        None

    Raises:
        InventoryError: Listing ``interfaces[n]`` for each one.
    """
    if tier is not InterestClass.IGNORED:
        return
    issues = [Issue(f"interfaces[{n}]", f"{device} {_name(i)}: {IGNORE_REFUSED}")
              for n, i in enumerate(found) if i.annotation.carries_circuit]  # fmt: skip
    if issues:
        raise InventoryError("interfaces", issues)


def _write(uow: MetadataUnitOfWork, now: datetime, name: str, iface: Interface,
           mark: InterestClass | None, who: tuple[str, str | None]) -> None:  # fmt: skip
    """Store one interface's new mark with its audit event.

    Args:
        uow: The open unit of work.
        now: The clock's time (UTC).
        name: The interface as operators name it, with its device.
        iface: The interface as read.
        mark: Its new mark.
        who: The actor and the API request, if any.

    Returns:
        None

    Raises:
        ConflictError: If another writer changed it inside this unit of work's window.
    """
    at = max(now, iface.updated_at)
    note = replace(iface.annotation, interest=mark)
    uow.interfaces.update(replace(iface, annotation=note, updated_at=at), writer=API_MANAGED)
    line = diff([("interest", iface.annotation.interest, mark)])
    audit(uow, at, who[0], tier_action(iface.annotation.interest, mark), ("interface", iface.id),
          f"{name}: {'; '.join(line)}", who[1])  # fmt: skip
