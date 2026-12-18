"""Join a record of vakr's with the one of hirdir's that it is (META-019, blueprint E.43 #10).

A person confirms a first match, and only then are the two joined: vakr's record
gets the key in hirdir and belongs to hirdir. Nothing else changes here. The
next ``vakr inventory apply`` gives the record what hirdir says of it, so a
person reads that in ``vakr inventory plan`` first. The record keeps its ID, and
with it its graphs, its credential and its tags, and polling goes on.

A circuit that was typed by hand gets its key on the interface (E.43 #28).

Dependencies:
    vakr.inventory.source.planner, pick: The plan with its proposals, and which one is meant.

Safety:
    One transaction, with an audit event for each match. The plan is worked out
    inside it, so a match that is not open any more is refused.

Example:
    >>> confirm(factory, bundle, terms, "cli:netops", clock, None)  # doctest: +SKIP
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any
from uuid import UUID

from vakr.domain.control import AuditEvent
from vakr.domain.enums import AuditOutcome
from vakr.domain.ids import AuditEventId, new_id
from vakr.domain.inventory import API_MANAGED, Device
from vakr.domain.ownership import ManagedBy
from vakr.domain.source import HIRDIR
from vakr.inventory.model import FILE_OWNER
from vakr.inventory.reads import device_interfaces
from vakr.inventory.source.leave import folded
from vakr.inventory.source.pick import Pick, by_hand, proposed
from vakr.inventory.source.plan_model import SourceProposal
from vakr.inventory.source.planner import make_source_plan
from vakr.inventory.source.records import Bundle
from vakr.inventory.source.render import plain
from vakr.inventory.source.stored import load_stored
from vakr.inventory.source.terms import Terms
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWork, MetadataUnitOfWorkFactory

MAX_SUMMARY = 1_000  # audit summaries stay readable and bounded


@dataclass(frozen=True, slots=True)
class Joined:
    """One match that was made.

    Attributes:
        match: The match.
        owner: Who managed vakr's record before.
    """

    match: SourceProposal
    owner: ManagedBy


def confirm(factory: MetadataUnitOfWorkFactory, bundle: Bundle, terms: Terms, actor: str,
            clock: Clock, pick: Pick | None) -> tuple[Joined, ...]:  # fmt: skip
    """Make the matches that a person confirmed.

    Args:
        factory: Opens units of work.
        bundle: What hirdir says; it passed ``bundle.check_pull``.
        terms: What the configuration says.
        actor: Who confirms, such as ``cli:netops``.
        clock: Time source.
        pick: One match; ``None`` for every sure one.

    Returns:
        tuple[Joined, ...]: What was joined; empty when nothing was open.

    Raises:
        MatchError: If that match is not open; nothing is written.
        DomainError: If storage refuses a write; nothing is written.
    """
    now = clock.now_utc()
    with factory() as uow:
        stored = load_stored(uow)
        plan = make_source_plan(bundle, stored, terms, now)
        if pick is None:
            chosen: Sequence[SourceProposal] = [p for p in plan.proposals if p.sure]
        elif pick.name is None:
            chosen = proposed(plan, stored, bundle, pick.hid)
        else:
            chosen = [by_hand(uow, plan, stored, bundle, pick)]
        done = tuple(_join(uow, match, actor, now) for match in chosen)
        if done:
            uow.commit()
    return done


def _join(uow: MetadataUnitOfWork, match: SourceProposal, actor: str, now: datetime) -> Joined:
    """Give vakr's record its key, and hand it to hirdir.

    Args:
        uow: The open unit of work.
        match: The match.
        actor: Who confirmed it.
        now: When (UTC).

    Returns:
        Joined: What was done.

    Raises:
        DomainError: From the repositories.
    """
    record: Any = match.record
    owner, at = record.managed_by, max(now, getattr(record, "updated_at", now))
    if match.kind == "circuit":
        note = replace(record.annotation, circuit_hid=UUID(match.hid))
        uow.interfaces.update(replace(record, annotation=note, updated_at=at), writer=HIRDIR)
    else:
        store: Any = getattr(uow, f"{match.kind}s")
        moved = store.transfer_owner(record.id, HIRDIR, expected_version=record.version, at=at)
        layers = folded(moved) if isinstance(moved, Device) else {}  # the file's stop stays
        store.update(replace(moved, hid=UUID(match.hid), **layers), writer=HIRDIR)
        if isinstance(record, Device):
            _release(uow, record, now)
    how = f"the same {match.agrees}" if match.agrees else "paired by hand"
    what = f"{match.label} is {match.name} ({match.hid}) in hirdir; {how}"
    entity = "interface" if match.kind == "circuit" else match.kind
    said = plain(f"{what}; managed by {owner} before")[:MAX_SUMMARY]
    uow.audit.append(AuditEvent(new_id(AuditEventId), now, actor, "inventory.source.match", entity,
                                record.id, AuditOutcome.SUCCESS, said))  # fmt: skip
    return Joined(match, owner)


def _release(uow: MetadataUnitOfWork, device: Device, now: datetime) -> None:
    """Give the claimed interfaces of a device back to the web UI, as they are.

    ``inventory.toml`` can't hold an annotation for a device that it doesn't declare, so the
    file would have no way to change or release them.

    Args:
        uow: The open unit of work.
        device: The device, which hirdir manages from now on.
        now: When (UTC).

    Returns:
        None

    Raises:
        DomainError: From the repositories.
    """
    for port in device_interfaces(uow, device.id):
        if port.managed_by == FILE_OWNER:
            uow.interfaces.transfer_owner(port.id, API_MANAGED, expected_version=port.version,
                                          at=max(now, port.updated_at))  # fmt: skip
