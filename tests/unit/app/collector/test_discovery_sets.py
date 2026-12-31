"""Tests for the read of object sets at discovery (ADR-038, DISC-002, DISC-009, E.46).

Dependencies:
    tests.simulators.snmp.hardware_dataset: The simulator's hardware shapes.
    tests.unit.discovery.objset_session: An in-memory session.

Example:
    >>> T0.year
    2026
"""

import asyncio
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID

from tests.contract import contract_samples as s
from tests.simulators.snmp.hardware_dataset import STACK_SERIALS, hardware_records
from tests.unit.discovery.objset_session import RecordSession
from vakr.adapters.memory import memory_uow_factory
from vakr.app.collector.discovery_sets import SetReadingInventory, read_sets
from vakr.discovery.model import DiscoveryResult, SubtableResult, SubtableStatus, SystemFacts
from vakr.domain.ids import CollectorId, new_id
from vakr.domain.inventory import Device
from vakr.domain.object_sets import ENTITY_SET, STACKWISE_SET, SYSTEM_SET
from vakr.domain.observed_identity import device_hardware
from vakr.domain.set_values import ReadOutcome
from vakr.inventory.service_sets import SetReadingService
from vakr.policy.rules_parse import parse_policy
from vakr.ports.snmp import GetResult, Oid, WalkResult

T0 = datetime(2026, 12, 1, tzinfo=UTC)
SYSTEM = SystemFacts("Cisco IOS XE", "1.3.6.1.4.1.9.1.2694", 1, "", "core-1.example.net", "Lab")


class _Clock:
    """A clock that stands still until moved."""

    def __init__(self) -> None:
        """Start at T0.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        self.now = T0

    def now_utc(self) -> datetime:
        """Return the time.

        Args:
            None

        Returns:
            datetime: The time.

        Raises:
            None
        """
        return self.now

    def monotonic(self) -> float:
        """Return seconds since T0.

        Args:
            None

        Returns:
            float: Seconds.

        Raises:
            None
        """
        return (self.now - T0).total_seconds()


class _SlowSession(RecordSession):
    """A session whose every request takes a minute of the clock's time."""

    def __init__(self, records: Sequence, clock: _Clock) -> None:
        """Serve the records and move the clock.

        Args:
            records: The device's records.
            clock: The clock that each request moves.

        Returns:
            None

        Raises:
            None
        """
        super().__init__(records)
        self._clock = clock

    async def walk(self, root: Oid) -> WalkResult:
        """Walk, a minute later.

        Args:
            root: The subtree.

        Returns:
            WalkResult: The varbinds.

        Raises:
            None
        """
        self._clock.now += timedelta(minutes=1)
        return await super().walk(root)

    async def get(self, oids: Sequence[Oid], *, text: bool = False) -> GetResult:
        """Get, a minute later.

        Args:
            oids: The OIDs.
            text: Whether values may be texts.

        Returns:
            GetResult: The answers.

        Raises:
            None
        """
        self._clock.now += timedelta(minutes=1)
        return await super().get(oids, text=text)


def _setup() -> tuple[SetReadingService, Device, _Clock]:
    """Store one device and build the service with no rules.

    Args:
        None

    Returns:
        tuple: The service, the device and the clock.

    Raises:
        None
    """
    factory, clock = memory_uow_factory(), _Clock()
    hid = UUID("0193a8e2-6c1f-7a10-8b2c-3d4e5f000001")
    with factory() as uow:
        device = uow.devices.add(s.device("core-1", poll_address="core-1.example.net", hid=hid))
        uow.commit()
    service = SetReadingService(factory, new_id(CollectorId), parse_policy({}), clock)
    return service, device, clock


def _discover(service: SetReadingService, dev: Device, clock: _Clock, shape: str,
              session: RecordSession | None = None) -> RecordSession:  # fmt: skip
    """Run one read of the sets against a hardware shape.

    Args:
        service: The service.
        dev: The device as discovery polls it.
        clock: The clock.
        shape: A shape of ``hardware_records``.
        session: The session; one over the shape's records when left out.

    Returns:
        RecordSession: The session, with its counts.

    Raises:
        None
    """
    session = session or RecordSession(hardware_records(shape))
    table = SubtableResult("system", SubtableStatus.COMPLETE, 5)
    began = clock.now
    found = DiscoveryResult("192.0.2.10:161", began, began, 0.1, SYSTEM, (), (table,))
    asyncio.run(read_sets(service, session, clock, timedelta(days=7), dev, found))
    return session


def _stored(service: SetReadingService, dev: Device) -> dict:
    """Return the device's stored sets.

    Args:
        service: The service.
        dev: The device.

    Returns:
        dict: Set name to stored set.

    Raises:
        None
    """
    with service._factory() as uow:
        return uow.inventory_values.sets([dev.id]).get(dev.id, {})


def test_disc002_a_stack_of_three_is_read_and_its_members_derived() -> None:
    """DISC-002, ADR-038: system, entity-physical, then cisco-stackwise on its observed form.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    service, dev, clock = _setup()
    assert isinstance(service, SetReadingInventory)
    _discover(service, dev, clock, "stack3")
    sets = _stored(service, dev)
    assert set(sets) == {SYSTEM_SET, ENTITY_SET, STACKWISE_SET}
    blank = [v for v in sets[SYSTEM_SET].values if v.object_name == "sys_contact"]
    assert [v.value for v in blank] == [""]  # kept as the device gave it (E.46 #5)
    hw = device_hardware(sets)
    assert hw.form is not None
    assert hw.form.value == "stack"
    assert sorted(m.serial_number for m in hw.members if m.serial_number) == sorted(
        STACK_SERIALS.values())  # fmt: skip


def test_adr038_a_router_takes_no_stackwise_read() -> None:
    """ADR-038: a router matches neither form stack nor the required table.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    service, dev, clock = _setup()
    _discover(service, dev, clock, "router")
    assert set(_stored(service, dev)) == {SYSTEM_SET, ENTITY_SET}


def test_disc009_an_unsupported_set_waits_for_the_reprobe() -> None:
    """DISC-009: no ENTITY-MIB is not asked again until the re-probe interval passes.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    service, dev, clock = _setup()
    first = _discover(service, dev, clock, "none")
    assert _stored(service, dev)[ENTITY_SET].read.outcome is ReadOutcome.UNSUPPORTED
    clock.now = T0 + timedelta(days=1)
    assert _discover(service, dev, clock, "none").walks == 0 < first.walks
    clock.now = T0 + timedelta(days=8)
    assert _discover(service, dev, clock, "none").walks == first.walks


def test_e46_capability_memory_ends_with_a_new_key() -> None:
    """DISC-009, E.46 #60: what the old hardware lacked is asked again of the new at once.

    The old unit has no ENTITY-MIB. hirdir gives the device a new key for its new
    unit, and the rediscovery a minute later reads the set, not 7 days later.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    service, dev, clock = _setup()
    _discover(service, dev, clock, "none")
    assert _stored(service, dev)[ENTITY_SET].read.outcome is ReadOutcome.UNSUPPORTED
    clock.now = T0 + timedelta(minutes=1)
    new = replace(dev, hid=UUID("0193a8e2-6c1f-7a10-8b2c-3d4e5f000002"))
    _discover(service, new, clock, "router")
    read = _stored(service, dev)[ENTITY_SET].read
    assert (read.outcome, read.polled_as) == (ReadOutcome.COMPLETE, new.polled_as)


def test_e46_a_set_left_out_by_a_rule_is_dropped() -> None:
    """E.46 #29, POLICY-004: object_sets_exclude stops the read and drops the stored set.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    service, dev, clock = _setup()
    _discover(service, dev, clock, "stack3")
    service.replace_policy(parse_policy({"interface_policy": {"rules": [
        {"name": "lab", "object_sets_exclude": [STACKWISE_SET]}]}}))  # fmt: skip
    clock.now = T0 + timedelta(hours=1)
    session = _discover(service, dev, clock, "stack3")
    assert set(_stored(service, dev)) == {SYSTEM_SET, ENTITY_SET}
    assert session.walks == 1  # the class column; the rest are GETs


def test_e46_each_read_keeps_when_it_began_and_the_device_it_polled() -> None:
    """E.46 #39, #59, DISC-008: ``read_at`` is when a read began; its address and key mark it.

    A read that ends after a change began before it: what it saw may be the old
    hardware. So each read keeps when it began, and the address and hirdir key of
    the device that discovery polled.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    service, dev, clock = _setup()
    clock.now = T0 + timedelta(hours=1)
    began = clock.now
    _discover(service, dev, clock, "stack3", _SlowSession(hardware_records("stack3"), clock))
    reads = {name: one.read for name, one in _stored(service, dev).items()}
    assert reads[SYSTEM_SET].read_at == began  # discovery's own read
    assert reads[ENTITY_SET].read_at == began  # read first, nothing asked before it
    assert began < reads[STACKWISE_SET].read_at < clock.now  # after the entity read's requests
    assert {(r.poll_address, r.hid) for r in reads.values()} == {(dev.poll_address, dev.hid)}
