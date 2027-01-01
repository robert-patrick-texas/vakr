"""Apply an inventory plan through one metadata unit of work, with audit (META-008, SEC-018).

``apply_inventory`` reads storage, validates the file against it, computes
the plan, and writes every change in the same unit of work, so an apply
either happens completely or not at all (DB-002). Records it creates are
owned by ``file:inventory.toml``. Each change gets its own audit event
naming the operator and what changed, plus one event for the whole apply.
An apply with nothing to change writes nothing (CFG-011).

Dependencies:
    vakr.inventory.plan, validate, snapshot: What to change, and whether it may.
    vakr.inventory.catalog: Tags and groups by name.

Safety:
    Audit summaries list field names and values the operator wrote; a
    comment is never echoed, and nothing here can see a secret.

Example:
    >>> plan, _ = apply_inventory(factory, inv, Checks(), "cli:netops", clock)  # doctest: +SKIP
"""

from dataclasses import dataclass, field, replace
from datetime import datetime
from uuid import UUID

from vakr.domain.control import AuditEvent
from vakr.domain.enums import AdminState, AuditOutcome
from vakr.domain.ids import AuditEventId, DeviceId, InterfaceId, new_id
from vakr.domain.inventory import Device
from vakr.domain.ownership import API_MANAGED
from vakr.inventory.catalog import ensure_groups, ensure_tags
from vakr.inventory.collectors import choices_of
from vakr.inventory.errors import InventoryError
from vakr.inventory.model import (
    FILE_OWNER,
    AnnotationEntry,
    DeviceEntry,
    InventoryFile,
    RegionEntry,
    SiteEntry,
)
from vakr.inventory.placing import Placed, place
from vakr.inventory.plan import make_plan
from vakr.inventory.plan_model import Action, Change, InventoryPlan
from vakr.inventory.snapshot import load_snapshot
from vakr.inventory.validate import Checks, Findings, validate
from vakr.inventory.write_places import make_room, require_open_places, store_spot
from vakr.inventory.writes import FROM_FILE, Written, annotate, found, require_polled
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWork, MetadataUnitOfWorkFactory

MAX_SUMMARY = 1_000  # audit summaries stay readable and bounded


@dataclass(slots=True)
class _Run:
    """One apply in progress.

    Attributes:
        uow: The open unit of work.
        actor: Who applies, for audit.
        now: Apply time (UTC).
        placed: Where the file's regions, sites and devices are.
        written: Each device that the apply wrote, before and after.
    """

    uow: MetadataUnitOfWork
    actor: str
    now: datetime
    placed: Placed
    written: list[Written] = field(default_factory=list)


def _audit(run: _Run, action: str, kind: str, object_id: UUID | None, summary: str) -> None:
    """Append one audit event (SEC-018).

    Args:
        run: The apply.
        action: Action code.
        kind: Object type.
        object_id: The object, if any.
        summary: Redacted change summary.

    Returns:
        None

    Raises:
        DuplicateError: Never in practice; IDs are new.
    """
    event = AuditEvent(new_id(AuditEventId), run.now, run.actor, action, kind, object_id,
                       AuditOutcome.SUCCESS, summary[:MAX_SUMMARY])  # fmt: skip
    run.uow.audit.append(event)


def _device_record(run: _Run, entry: DeviceEntry, base: Device) -> Device:
    """Return ``base`` with every field the file sets.

    Args:
        run: The apply.
        entry: The device entry.
        base: A new or stored device.

    Returns:
        Device: The record to write.

    Raises:
        ValidationError: If the address contradicts the address family.
    """
    # The file's state is the source layer; vakr's own state stays as a person set it (ADR-040).
    said = replace(base.from_source, admin_state=entry.admin_state)
    return replace(
        base, name=entry.name, poll_address=entry.address, address_family=entry.address_family,
        site_id=run.placed.device_sites[entry.at], from_source=said,
        poll_interval_s=entry.interval_s, discovery_interval_s=entry.discovery_interval_s,
        reachability=entry.reachability, credential_ref=entry.credential, comment=entry.comment,
        tags=ensure_tags(run.uow, entry.tags, FILE_OWNER, FROM_FILE),
        groups=ensure_groups(run.uow, entry.groups, FILE_OWNER, FROM_FILE),
        collector_choices=choices_of(base.collector_choices, run.placed.devices[entry.at],
                                     run.placed.collectors, run.now),
        updated_at=max(run.now, base.updated_at),
    )  # fmt: skip


def _device(run: _Run, change: Change, entry: DeviceEntry) -> UUID:
    """Create or update a device.

    Args:
        run: The apply.
        change: The change.
        entry: The device entry.

    Returns:
        UUID: The device's ID.

    Raises:
        DomainError: From the repository.
    """
    if change.record_id is None:
        device_id = DeviceId(entry.uuid or new_id(DeviceId))
        base = Device(device_id, entry.name, entry.address, FILE_OWNER, run.now, run.now,
                      address_family=entry.address_family)  # fmt: skip
        stored, new = None, run.uow.devices.add(_device_record(run, entry, base))
    else:
        key = DeviceId(change.record_id)
        stored = found(run.uow.devices.get(key), "device", key)
        new = run.uow.devices.update(_device_record(run, entry, stored), writer=FILE_OWNER)
    run.written.append((stored, new))
    return new.id


def _disable(run: _Run, change: Change) -> UUID:
    """Disable a device the file no longer declares, in the file's layer (11.2, META-009, E.45 #2).

    Args:
        run: The apply.
        change: The change.

    Returns:
        UUID: The device's ID.

    Raises:
        DomainError: From the repository.
    """
    key = DeviceId(found(change.record_id, "device", None))
    stored = found(run.uow.devices.get(key), "device", key)
    said = replace(stored.from_source, admin_state=AdminState.DISABLED)
    changed = replace(stored, from_source=said, updated_at=max(run.now, stored.updated_at))
    run.uow.devices.update(changed, writer=FILE_OWNER)
    return key


def _interface(run: _Run, change: Change) -> UUID:
    """Update or release a file-governed interface.

    Args:
        run: The apply.
        change: The change.

    Returns:
        UUID: The interface's ID.

    Raises:
        DomainError: From the repository.
    """
    entry = change.entry if isinstance(change.entry, AnnotationEntry) else None
    key = InterfaceId(found(change.record_id, "interface", None))
    stored = annotate(run.uow, key, entry, run.now, run.actor)
    if change.action is Action.RELEASE:
        run.uow.interfaces.transfer_owner(key, API_MANAGED, expected_version=stored.version,
                                          at=stored.updated_at)  # fmt: skip
    return key


def _execute(run: _Run, plan: InventoryPlan) -> None:
    """Write every change of the plan, in order, with one audit event each.

    Args:
        run: The apply.
        plan: The plan.

    Returns:
        None

    Raises:
        DomainError: From the repositories.
    """
    written = {c.entry.at for c in plan.changes if c.entry}
    make_room(run.uow, run.placed.regions, written, FILE_OWNER)
    make_room(run.uow, run.placed.sites, written, FILE_OWNER)
    for change in plan.changes:
        entry = change.entry
        if isinstance(entry, RegionEntry):
            object_id = store_spot(run.uow, run.placed.regions[entry.at], FILE_OWNER)
        elif isinstance(entry, SiteEntry):
            object_id = store_spot(run.uow, run.placed.sites[entry.at], FILE_OWNER)
        elif isinstance(entry, DeviceEntry):
            object_id = _device(run, change, entry)
        elif change.action is Action.DISABLE:
            object_id = _disable(run, change)
        else:
            object_id = _interface(run, change)
        summary = f"{change.name}: {'; '.join(change.details)}"
        _audit(
            run, f"inventory.{change.kind}.{change.action.value}", change.kind, object_id, summary
        )
    _audit(run, "inventory.apply", "inventory", None, f"{plan.source}: {plan.summary}")


def apply_inventory(
    factory: MetadataUnitOfWorkFactory, inv: InventoryFile, checks: Checks, actor: str, clock: Clock
) -> tuple[InventoryPlan, Findings]:
    """Validate the file against storage and apply its plan atomically.

    Args:
        factory: Opens units of work.
        inv: The parsed file.
        checks: Credential names and target guardrails.
        actor: Who applies, such as ``cli:netops`` (SEC-018).
        clock: Time source.

    Returns:
        tuple[InventoryPlan, Findings]: What was applied, and the warnings.

    Raises:
        InventoryError: If validation finds problems, or a device's site was retired while
            the apply ran; nothing is written.
        DomainError: If storage refuses a write, such as a concurrent edit;
            nothing is written.
    """
    with factory() as uow:
        snapshot = load_snapshot(uow, inv)
        placed = place(inv, snapshot, FILE_OWNER)
        findings = validate(inv, snapshot, checks, placed)
        if findings.problems:
            raise InventoryError(inv.source, findings.problems)
        plan = make_plan(inv, snapshot, placed)
        if plan.changes:
            run = _Run(uow, actor, clock.now_utc(), placed)
            _execute(run, plan)
            require_open_places(uow, plan, placed)  # retired or moved since the snapshot
            require_polled(uow, run.written)
            uow.commit()
    return plan, findings
