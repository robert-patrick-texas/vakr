"""Write the plan of a bundle, all or nothing, with audit (META-018, SEC-018, blueprint E.43).

The plan holds each record as it should be stored, so this only writes. Two
records may exchange a name, a code or a key in one plan, and a unique index
applies to each write. So a key that another record takes is put aside first.
A check, such as the brake (``brake``), may refuse the plan before it is written.

Dependencies:
    vakr.inventory.source.planner, stored: The plan and what it was worked out from.

Safety:
    One transaction. A record that somebody changed since it was read fails its
    version check, and then nothing is written (DB-003).

Example:
    >>> plan = apply_bundle(factory, bundle, Terms(), "cli:netops", clock)  # doctest: +SKIP
"""

from collections.abc import Callable, Hashable, Sequence
from dataclasses import replace
from datetime import datetime
from typing import Any

from vakr.domain.control import AuditEvent
from vakr.domain.enums import AuditOutcome
from vakr.domain.ids import AuditEventId, new_id
from vakr.domain.interfaces import Interface
from vakr.domain.source import HIRDIR
from vakr.inventory.collectors import start_choices
from vakr.inventory.reads import expected_collectors
from vakr.inventory.source.plan_model import SourceChange, SourcePlan
from vakr.inventory.source.planner import make_source_plan
from vakr.inventory.source.records import Bundle
from vakr.inventory.source.settle import keys_of
from vakr.inventory.source.stored import in_use, load_stored
from vakr.inventory.source.terms import Terms
from vakr.inventory.tier_events import note_tier_move
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWork, MetadataUnitOfWorkFactory

MAX_SUMMARY = 1_000  # audit summaries stay readable and bounded
_STORES = {"region": "regions", "site": "sites", "device": "devices", "interface": "interfaces"}


def apply_bundle(factory: MetadataUnitOfWorkFactory, bundle: Bundle, terms: Terms, actor: str,
                 clock: Clock, check: Callable[[SourcePlan], None] = lambda _: None
                 ) -> SourcePlan:  # fmt: skip
    """Plan a bundle against storage, and write the plan.

    Args:
        factory: Opens units of work.
        bundle: What hirdir says; it passed ``bundle.check_pull``.
        terms: What the configuration says.
        actor: Who applies, such as ``cli:netops``.
        clock: Time source.
        check: Looks at the plan before anything is written, and raises to refuse it.

    Returns:
        SourcePlan: What was written, and what waits.

    Raises:
        Exception: What ``check`` raises; nothing is written.
        DomainError: If storage refuses a write, such as a record that somebody changed
            meanwhile; nothing is written.
    """
    now = clock.now_utc()
    with factory() as uow:
        plan = make_source_plan(bundle, load_stored(uow), terms, now)
        check(plan)
        if plan.changes:
            _write(uow, plan, actor, now)
            uow.commit()
    return plan


def _write(uow: MetadataUnitOfWork, plan: SourcePlan, actor: str, now: datetime) -> None:
    """Write every change in the plan's order, with one audit event each and one for the whole.

    Args:
        uow: The open unit of work.
        plan: The plan.
        actor: Who applies.
        now: When (UTC).

    Returns:
        None

    Raises:
        DomainError: From the repositories.
    """
    changes = [_taken_back(uow, change, now) for change in plan.changes]
    moved = _put_aside(uow, changes)
    new = any(c.stored is None and c.kind == "device" for c in changes)
    starts = start_choices(expected_collectors(uow), now) if new else ()
    for change in changes:
        record: Any = change.record
        store: Any = getattr(uow, _STORES[change.kind])
        if change.stored is None:
            if change.kind == "device":
                record = replace(record, collector_choices=starts)
            store.add(record)
        else:
            fields: dict[str, Any] = {"version": change.stored.version + (record.id in moved)}
            if hasattr(record, "updated_at"):  # a region and a site have none
                fields["updated_at"] = max(now, record.updated_at)
            store.update(replace(record, **fields), writer=HIRDIR)
            if isinstance(change.stored, Interface):  # a circuit takes an Ignore back (E.45 #19)
                note_tier_move(uow, change.stored, record, actor=actor, at=now)
        _audit(uow, actor, now, f"inventory.source.{change.kind}.{change.step.value}", change)
    _audit(uow, actor, now, "inventory.source.apply", None, f"{plan.source}: {plan.summary}")


def _unique(record: Any) -> dict[Hashable, str]:
    """List what storage keeps unique of a record.

    Args:
        record: A region, a site or a device, or ``None``.

    Returns:
        dict[Hashable, str]: The field behind each key. An address is not unique in storage.

    Raises:
        None
    """
    keys = {key: field for key, field in keys_of(record).items() if field != "address"}
    if record is not None and record.hid is not None and in_use(record):
        keys["hid", record.hid] = "hid"
    return keys


def _taken_back(uow: MetadataUnitOfWork, change: SourceChange, now: datetime) -> SourceChange:
    """Hand a record that vakr adopted to hirdir again, before anything else is written of it.

    Args:
        uow: The open unit of work.
        change: The change.
        now: When (UTC).

    Returns:
        SourceChange: The same, from the record as it is stored now.

    Raises:
        DomainError: From the repositories.
    """
    stored: Any = change.stored
    if stored is None or change.kind == "interface" or stored.managed_by == HIRDIR:
        return change  # an interface keeps its owner: hirdir decides its circuit alone
    moved = getattr(uow, _STORES[change.kind]).transfer_owner(
        stored.id, HIRDIR, expected_version=stored.version,
        at=max(now, getattr(stored, "updated_at", now)))  # fmt: skip
    return replace(change, stored=moved)


def _put_aside(uow: MetadataUnitOfWork, plan: Sequence[SourceChange]) -> set[Any]:
    """Free each key that another record of the plan takes before its holder is written.

    Args:
        uow: The open unit of work.
        plan: The changes of the plan.

    Returns:
        set[Any]: The IDs of the records that were written once already.

    Raises:
        DomainError: From the repositories.
    """
    moved = set()
    for kind in ("region", "site", "device"):
        changes = [c for c in plan if c.kind == kind]
        takes = {key: c.record.id for c in changes for key in _unique(c.record)}
        for change in changes:
            stored: Any = change.stored
            left = {field for key, field in _unique(stored).items()
                    if takes.get(key, stored and stored.id) != (stored and stored.id)}  # fmt: skip
            if not left:
                continue
            free = {"name": f"~{stored.id}", "code": None, "hid": None}
            store: Any = getattr(uow, _STORES[kind])
            store.update(replace(stored, **{f: free[f] for f in left}), writer=HIRDIR)
            moved.add(stored.id)
    return moved


def _audit(uow: MetadataUnitOfWork, actor: str, now: datetime, action: str,
           change: SourceChange | None, summary: str = "") -> None:  # fmt: skip
    """Append one audit event.

    Args:
        uow: The open unit of work.
        actor: Who applies.
        now: When (UTC).
        action: The action's code.
        change: The change, or ``None`` for the whole plan.
        summary: The text for the whole plan.

    Returns:
        None

    Raises:
        DuplicateError: Never in practice; IDs are new.
    """
    if change is not None:
        summary = f"{change.name}: {'; '.join(change.details)}"
    kind, key = (change.kind, change.record.id) if change else ("inventory", None)
    uow.audit.append(AuditEvent(new_id(AuditEventId), now, actor, action, kind, key,
                                AuditOutcome.SUCCESS, summary[:MAX_SUMMARY]))  # fmt: skip
