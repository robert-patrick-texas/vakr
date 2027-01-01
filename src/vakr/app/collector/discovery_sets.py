"""Read a device's object sets during its discovery (ADR-038, DISC-002, DISC-009).

The primary reads them for every device, and the peer for those that the primary
does not read (``reads_sets``, MPOS-010).

``read_sets`` runs inside discovery's SNMP session, after the walk of
interfaces. It stores the system group from discovery's own read as the set
``system`` (E.46 #2), then reads each set the device takes, in load order:
``entity-physical`` first, because ``cisco-stackwise`` matches on the
``observed_form`` that its fresh read gives. A set whose last read was
``unsupported`` is not asked again until ``snmp.capability_reprobe_interval``
has passed (capability memory, DISC-009), unless the device has a new address
or hirdir key since (E.46 #25, #60). A stored set that the device no
longer takes is dropped (E.46 #29). Everything is written in one unit of
work, before inventory builds the new plan, so the plan's facts see it. Each
read is stamped with when it began and with the address and hirdir key of the
device that was polled, so the report to hirdir can tell a read of old
hardware from one of new (E.46 #39, #59).

Dependencies:
    asyncio: The worker thread for the metadata database.
    vakr.discovery.set_read: The bounded read of one set.
    vakr.inventory.service_sets: The context and the write.

Safety:
    GETs and walks only, one set after another inside the session's budget.

Example:
    >>> due(None, None, None)  # never read: ask
    True
"""

import asyncio
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Protocol, runtime_checkable

from vakr.app.collector.inventory import InventorySource
from vakr.discovery.model import DiscoveryResult, SubtableStatus
from vakr.discovery.set_read import SetReading, read_set
from vakr.domain.ids import DeviceId
from vakr.domain.inventory import Device
from vakr.domain.object_sets import MAX_VALUE_CHARS, SCALAR_INDEX, SYSTEM_SET
from vakr.domain.observed import SYSTEM_OBJECTS
from vakr.domain.set_values import ReadOutcome, SetRead, SetValue, StoredSet
from vakr.inventory.service_sets import SetContext
from vakr.policy.facts_hardware import hardware_facts
from vakr.policy.object_sets_match import choose_sets
from vakr.ports.clock import Clock
from vakr.ports.snmp import SnmpSession


@runtime_checkable
class SetReadingInventory(InventorySource, Protocol):
    """An inventory source that takes object sets: a primary's, or a peer's for its walks."""

    def reads_sets(self, device_id: DeviceId) -> bool:
        """Tell whether a discovery on this node reads a device's object sets.

        Args:
            device_id: The device.

        Returns:
            bool: Always true on a primary; on a peer, where the primary does not read the device.

        Raises:
            None
        """
        ...

    def set_context(self, device_id: DeviceId) -> SetContext:
        """Return what the choice and the read of a device's sets need.

        Args:
            device_id: The device.

        Returns:
            SetContext: Its facts, stored sets, the sets and the rules.

        Raises:
            NotFoundError: If the device is gone.
        """
        ...

    def record_sets(
        self, device_id: DeviceId, reads: Sequence[StoredSet], drop: Sequence[str]
    ) -> None:
        """Store the reads and drop the sets the device no longer takes.

        Args:
            device_id: The device.
            reads: Each read with its values.
            drop: Names of the stored sets to drop.

        Returns:
            None

        Raises:
            StorageError: If the store cannot be written.
        """
        ...


def system_set(device: Device, found: DiscoveryResult) -> StoredSet:
    """Turn discovery's read of the system group into the set ``system`` (E.46 #2).

    A blank answer is kept as ``''``; the derivation makes it missing. The read began
    when discovery began.

    Args:
        device: The device that was polled.
        found: The discovery.

    Returns:
        StoredSet: The read and its values at row ``0``.

    Raises:
        None
    """
    s, at = found.system, found.started_at
    texts = dict(zip(SYSTEM_OBJECTS, (s.sys_descr, s.sys_object_id, s.sys_name, s.sys_contact,
                                      s.sys_location), strict=True))  # fmt: skip
    table = next((t for t in found.subtables if t.name == "system"), None)
    absent = tuple(n for n, v in texts.items() if v is None)
    broke = table is None or table.error is not None
    values = tuple((n, SCALAR_INDEX, v[:MAX_VALUE_CHARS])
                   for n, v in texts.items() if v is not None)  # fmt: skip
    if table is None or table.status is SubtableStatus.FAILED:
        reading = SetReading(ReadOutcome.FAILED, failed=SYSTEM_OBJECTS, values=values)
    elif len(absent) == len(texts):
        reading = SetReading(ReadOutcome.UNSUPPORTED, SYSTEM_OBJECTS)
    else:
        failed, unsupported = (absent, ()) if broke else ((), absent)
        outcome = ReadOutcome.PARTIAL if failed else ReadOutcome.COMPLETE
        reading = SetReading(outcome, unsupported, failed, values)
    return _stored(device, SYSTEM_SET, reading, at)


def due(stored: StoredSet | None, now: datetime | None, reprobe: timedelta | None) -> bool:
    """Tell whether a set is asked again (capability memory, DISC-009).

    Args:
        stored: The set's stored read, or ``None`` when never read.
        now: The time (UTC).
        reprobe: ``snmp.capability_reprobe_interval``.

    Returns:
        bool: False only while a read that found the set unsupported is
        younger than the re-probe interval.

    Raises:
        None
    """
    if stored is None or stored.read.outcome is not ReadOutcome.UNSUPPORTED:
        return True
    return now is None or reprobe is None or now - stored.read.read_at >= reprobe


def _stored(device: Device, name: str, reading: SetReading, at: datetime) -> StoredSet:
    """Turn a set's reading into the read and values the store takes.

    Args:
        device: The device that was polled: its address and hirdir key mark the read.
        name: The set.
        reading: What the read got.
        at: When it began (UTC).

    Returns:
        StoredSet: The read, and each value with ``since`` at the read time.

    Raises:
        None
    """
    read = SetRead(device.id, name, at, reading.outcome, reading.unsupported, reading.failed,
                   device.poll_address, device.hid)  # fmt: skip
    return StoredSet(read, tuple(SetValue(device.id, name, o, r, v, at)
                                 for o, r, v in reading.values))  # fmt: skip


async def read_sets(
    inventory: SetReadingInventory, session: SnmpSession, clock: Clock, reprobe: timedelta,
    device: Device, found: DiscoveryResult,
) -> None:  # fmt: skip
    """Read and store the sets a device takes, inside its discovery's session.

    Args:
        inventory: The inventory, which reads this device's sets.
        session: The open session.
        clock: UTC time for each read.
        reprobe: ``snmp.capability_reprobe_interval``.
        device: The device as this discovery polls it.
        found: Its discovery, which answered.

    Returns:
        None

    Raises:
        NotFoundError: If the device is gone.
        StorageError: If the store cannot be read or written.
    """
    ctx = await asyncio.to_thread(inventory.set_context, device.id)
    fresh = {SYSTEM_SET: system_set(device, found)}
    taken: set[str] = set()
    for rule in ctx.rules:
        name = rule.object_set.name
        # A failed read keeps what is stored (DISC-008), so the facts do too.
        seen = {**ctx.stored, **{k: v for k, v in fresh.items()
                                 if v.read.outcome is not ReadOutcome.FAILED}}  # fmt: skip
        facts = replace(ctx.facts, hardware=hardware_facts(ctx.said, seen, ctx.models))
        if not next(c for c in choose_sets(facts, ctx.rules, ctx.policy) if c.name == name).taken:
            continue
        taken.add(name)
        began = clock.now_utc()
        stored = ctx.stored.get(name)
        if stored is not None and stored.read.polled_as != device.polled_as:
            stored = None  # what other hardware lacked says nothing of this one (E.46 #60)
        if due(stored, began, reprobe):
            reading = await read_set(session, rule.object_set)
            fresh[name] = _stored(device, name, reading, began)
    drop = tuple(n for n in ctx.stored if n != SYSTEM_SET and n not in taken)
    await asyncio.to_thread(inventory.record_sets, device.id, tuple(fresh.values()), drop)
