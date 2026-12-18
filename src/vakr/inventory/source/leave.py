"""Give hirdir's records back to vakr, all or one (META-019, META-020, blueprint E.43 #10, #33).

``vakr inventory adopt``: once ``[inventory.source]`` is taken out of the
configuration, nobody changes the fields that hirdir decided: hirdir doesn't reach
vakr, and vakr refuses. Adopting gives every region, site and device to vakr, so
that an admin can change them.

- A device keeps the state that counts, so nothing starts or stops. hirdir's own
  state goes into vakr's, and an admin can change it from then on.
- The keys of regions, sites and devices stay, so a later return needs no first
  match: ``vakr inventory apply`` takes back what hirdir still has in use.
- A circuit stays as it is and loses its keys, because they say that hirdir
  decides it.

``vakr inventory match --undo``: takes one match back. The record goes to vakr in
the same way and loses its key too, with all that only hirdir says of it. So its
key is open again, for the right record.

Dependencies:
    vakr.ports.metadata: One unit of work.

Safety:
    One transaction, with an audit event for each record.

Example:
    >>> from vakr.adapters.memory import memory_uow_factory
    >>> from vakr.ports.clock import SystemClock
    >>> sum(adopt(memory_uow_factory(), "cli:netops", SystemClock()).values())
    0
"""

from collections import Counter
from dataclasses import replace
from datetime import datetime
from typing import Any
from uuid import UUID

from vakr.domain.control import AuditEvent
from vakr.domain.enums import AuditOutcome
from vakr.domain.ids import AuditEventId, new_id
from vakr.domain.inventory import API_MANAGED, Device
from vakr.domain.source import HIRDIR, FromSource
from vakr.inventory.reads import all_devices, all_regions, all_sites, device_interfaces
from vakr.inventory.source.stored import by_hid
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWork, MetadataUnitOfWorkFactory


def adopt(factory: MetadataUnitOfWorkFactory, actor: str, clock: Clock) -> Counter[str]:
    """Give every record of hirdir's to vakr.

    Args:
        factory: Opens units of work.
        actor: Who runs the command, such as ``cli:netops``.
        clock: Time source.

    Returns:
        Counter[str]: How many records of each kind: ``region``, ``site``, ``device``, ``circuit``.

    Raises:
        DomainError: If storage fails or refuses a write; nothing is written.
    """
    now, done, circuits = clock.now_utc(), Counter[str](), set[UUID]()
    with factory() as uow:
        devices = all_devices(uow)
        for device in devices:
            circuits |= _circuits(uow, device, actor, now)
        done["circuit"] = len(circuits)  # both ends of one may be in vakr
        for kind, records in (("region", all_regions(uow)), ("site", all_sites(uow)),
                              ("device", devices)):  # fmt: skip
            for record in records:
                if record.managed_by == HIRDIR:
                    _take(uow, kind, record, actor, now)
                    done[kind] += 1
        uow.commit()
    return +done


def undo(factory: MetadataUnitOfWorkFactory, hid: UUID, actor: str, clock: Clock) -> str | None:
    """Take one match back, so that the key and the record can each be matched again.

    Args:
        factory: Opens units of work.
        hid: The key in hirdir of a region, a site, a device or a circuit.
        actor: Who runs the command, such as ``cli:netops``.
        clock: Time source.

    Returns:
        str | None: vakr's record, such as ``device 'edge1'``; ``None`` when none has the key.

    Raises:
        DomainError: If storage fails or refuses a write; nothing is written.
    """
    now = clock.now_utc()
    with factory() as uow:
        devices = all_devices(uow)
        for kind, known in (("region", by_hid(all_regions(uow))), ("site", by_hid(all_sites(uow))),
                            ("device", by_hid(devices))):  # fmt: skip
            if (record := known.get(hid)) is None:
                continue
            if isinstance(record, Device):
                _circuits(uow, record, actor, now)
            _take(uow, kind, record, actor, now, forget=True)
            uow.commit()
            return f"{kind} {record.name!r}"
        if set().union(*(_circuits(uow, device, actor, now, hid) for device in devices)):
            uow.commit()
            return f"circuit {hid}"
    return None


def folded(device: Device) -> dict[str, Any]:
    """Fold the source's state into vakr's own, when hirdir takes a device or lets it go (E.45 #12).

    The stricter of the two layers becomes vakr's own, so no device polls more
    than before. The source's Maintenance mark goes with its layer (E.45 #12).

    Args:
        device: The device.

    Returns:
        dict[str, Any]: The fields to change.

    Raises:
        None
    """
    return {"own_admin_state": device.admin_state,
            "from_source": replace(device.from_source, admin_state=None)}  # fmt: skip


def _take(uow: MetadataUnitOfWork, kind: str, record: Any, actor: str, now: datetime, *,
          forget: bool = False) -> None:  # fmt: skip
    """Give one record to vakr.

    Args:
        uow: The open unit of work.
        kind: ``region``, ``site`` or ``device``.
        record: The record.
        actor: Who runs the command.
        now: When (UTC).
        forget: Take the key away too, and what only hirdir says of a device.

    Returns:
        None

    Raises:
        DomainError: From the repositories.
    """
    store: Any = getattr(uow, f"{kind}s")
    said = f"{record.name}: {'match undone' if forget else 'hirdir -> vakr'}"
    at = max(now, getattr(record, "updated_at", now))
    fields: dict[str, Any] = {"hid": None} if forget else {}
    if isinstance(record, Device):
        fields |= folded(record) | {"updated_at": at}
        if forget:
            fields["from_source"] = FromSource()
        said = f"{said}; {record.admin_state.value}"
    if record.managed_by != HIRDIR:  # adopted before: only hirdir may write what is its own
        record = store.transfer_owner(record.id, HIRDIR, expected_version=record.version, at=at)
    if fields:
        record = store.update(replace(record, **fields), writer=HIRDIR)
    store.transfer_owner(record.id, API_MANAGED, expected_version=record.version, at=at)
    _audit(uow, kind, record.id, said, actor, now, "unmatch" if forget else "adopt")


def _circuits(uow: MetadataUnitOfWork, device: Device, actor: str, now: datetime,
              only: UUID | None = None) -> set[UUID]:  # fmt: skip
    """Take the keys off the circuits of one device. Everything else of them stays.

    Args:
        uow: The open unit of work.
        device: The device.
        actor: Who runs the command.
        now: When (UTC).
        only: The key of the one circuit that is meant; ``None`` for all of them.

    Returns:
        set[UUID]: The keys.

    Raises:
        DomainError: From the repositories.
    """
    found = [p for p in device_interfaces(uow, device.id) if p.annotation.circuit_hid is not None
             and only in (None, p.annotation.circuit_hid)]  # fmt: skip
    for port in found:
        note = replace(port.annotation, circuit_hid=None, carrier_hid=None)
        uow.interfaces.update(replace(port, annotation=note, updated_at=max(now, port.updated_at)),
                              writer=HIRDIR)  # fmt: skip
        said = f"{device.name} {port.if_name}: its circuit, hirdir -> vakr"
        _audit(uow, "interface", port.id, said, actor, now, "adopt" if only is None else "unmatch")
    return {p.annotation.circuit_hid for p in found if p.annotation.circuit_hid is not None}


def _audit(uow: MetadataUnitOfWork, entity: str, key: UUID, summary: str, actor: str,
           now: datetime, verb: str) -> None:  # fmt: skip
    """Append one audit event (SEC-018).

    Args:
        uow: The open unit of work.
        entity: The kind of record.
        key: The record.
        summary: What changed.
        actor: Who runs the command.
        now: When (UTC).
        verb: ``adopt`` or ``unmatch``.

    Returns:
        None

    Raises:
        DuplicateError: Never in practice; IDs are new.
    """
    action = f"inventory.source.{verb}"
    uow.audit.append(AuditEvent(new_id(AuditEventId), now, actor, action, entity, key,
                                AuditOutcome.SUCCESS, summary[:1_000]))  # fmt: skip
