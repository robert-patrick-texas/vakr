"""Discovery at the collector's start: a change made while it was stopped (DISC-002, E.48 #7).

A new poll address or hirdir key may be new hardware (E.46 #60). The running
collector sees such a change; a stopped one does not. So the primary's start
compares each device with the address and key of its stored reads.

Dependencies:
    tests.unit.app.collector.col_fakes: Devices and targets.
    tests.unit.query.hardware_testkit: Counts the store's reads.
    vakr.app.collector: The runner and the read at start.

Example:
    $ uv run pytest tests/unit/app/collector/test_col_discovery_start.py
"""

import asyncio
import logging
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import cast
from uuid import UUID

import pytest

from tests.integration.collector.collector_lab import LabInventory, make_root, wait_until
from tests.unit.app.collector.col_fakes import make_device, make_target
from tests.unit.query.hardware_testkit import count_reads
from vakr.adapters.memory import MemoryMetadataStore, memory_uow_factory
from vakr.app.collector import service as collector_service
from vakr.app.collector.build import build_parts
from vakr.app.collector.discovery import DiscoveryRunner
from vakr.app.collector.discovery_due import PolledAs
from vakr.app.collector.discovery_sets import SetReadingInventory
from vakr.app.collector.discovery_start import read_polled_as, remember_reads
from vakr.app.collector.peer_inventory import PeerInventory
from vakr.app.collector.plans import PlanBook
from vakr.app.collector.service import CollectorService
from vakr.app.collector.timings import ServiceTimings
from vakr.collectors.snmp import PollPlan
from vakr.domain.enums import ReachabilityStrategy
from vakr.domain.errors import StorageError
from vakr.domain.ids import CollectorId, DeviceId, new_id
from vakr.domain.inventory import Device
from vakr.domain.object_sets import SYSTEM_SET
from vakr.domain.set_values import ReadOutcome, SetRead, StoredSet
from vakr.inventory.service_sets import SetContext, SetReadingService
from vakr.inventory.source import seen
from vakr.ports.clock import ManualClock
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.ports.snmp import SnmpSessionFactory

NOW = datetime(2026, 12, 1, tzinfo=UTC)
SPREAD = ServiceTimings().discovery_spread_s
START = ServiceTimings(checkpoint_interval_s=0.2, health_interval_s=0.2, change_poll_s=0.1)
NEW_KEY = UUID(int=7)


class PrimaryInventory(LabInventory):
    """A lab inventory that reads object sets, as the primary's does (``SetReadingInventory``)."""

    def reads_sets(self, device_id: DeviceId) -> bool:  # noqa: ARG002 - contract
        """Read each device's sets, as a primary does.

        Args:
            device_id: The device.

        Returns:
            bool: True.

        Raises:
            None
        """
        return True

    def set_context(self, device_id: DeviceId) -> SetContext:
        """Stand in for the primary's set context; never called here.

        Args:
            device_id: The device.

        Returns:
            SetContext: Never.

        Raises:
            NotImplementedError: Always.
        """
        raise NotImplementedError(device_id)

    def record_sets(self, device_id: DeviceId, reads: Sequence[StoredSet],
                    drop: Sequence[str]) -> None:  # fmt: skip
        """Stand in for the primary's write of sets; never called here.

        Args:
            device_id: The device.
            reads: The reads.
            drop: The sets to drop.

        Returns:
            None

        Raises:
            NotImplementedError: Always.
        """
        raise NotImplementedError(device_id, reads, drop)


def _started(device: Device, read_as: dict[DeviceId, PolledAs], *, planned: bool = True,
             strategy: ReachabilityStrategy = ReachabilityStrategy.ICMP_GATED,
             ) -> DiscoveryRunner:  # fmt: skip
    """Start a runner as the collector does: the stored reads first, then the first re-plan.

    Args:
        device: The one device.
        read_as: Its stored address and key, as ``remember_reads`` gives them.
        planned: Whether it has a plan from an earlier run.
        strategy: Its reachability; ``icmp_only`` is the Ping state.

    Returns:
        DiscoveryRunner: The runner, after its first re-plan.

    Raises:
        None
    """
    clock, plans = ManualClock(NOW), PlanBook()
    if planned:
        plans.adopt(device.id, PollPlan(()), NOW)
    factory = cast("SnmpSessionFactory", None)  # replan opens no session
    runner = DiscoveryRunner(LabInventory([device]), factory, plans, clock, ServiceTimings(), "lab")
    runner.read_as = read_as
    runner.replan([make_target(device, strategy)])
    return runner


def _slot(device: Device) -> float | None:
    """Return when a device with a plan and no change is due: its grid slot (rule 4).

    Args:
        device: The device.

    Returns:
        float | None: Seconds until its slot.

    Raises:
        None
    """
    return _started(device, {}).due_in(device.id)


@pytest.mark.parametrize("stored", [("192.0.2.99", None), ("192.0.2.1", NEW_KEY)],
                         ids=["address", "key"])  # fmt: skip
def test_e48_a_change_while_stopped_is_discovered_soon(stored: PolledAs) -> None:
    """DISC-002, E.48 #7, E.46 #60: a read of another address or key makes it rule 5 at start.

    Args:
        stored: The address and key of the device's stored reads.

    Returns:
        None

    Raises:
        None
    """
    device = make_device(1)
    slot = _slot(device)
    assert slot is not None
    assert slot > SPREAD  # without the stored reads it would wait for its slot
    runner = _started(device, {device.id: stored})
    soon = runner.due_in(device.id)
    assert soon is not None
    assert 0 <= soon < SPREAD
    assert runner.read_as == {}  # known now: the next re-plan compares with the walk
    runner.replan([make_target(device)])
    assert runner.due_in(device.id) == soon


def test_e48_no_change_or_no_read_keeps_the_schedule() -> None:
    """DISC-002, E.48 #7: the same address and key keep the slot; no read keeps rules 3 and 4.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    device = make_device(1)
    slot = _slot(device)
    assert _started(device, {device.id: device.polled_as}).due_in(device.id) == slot
    other = make_device(2)
    assert _started(device, {other.id: ("192.0.2.99", None)}).due_in(device.id) == slot
    first = _started(device, {}, planned=False).due_in(device.id)  # never discovered: rule 3
    assert first is not None
    assert 0 <= first < SPREAD


def test_e48_a_ping_device_waits_and_is_compared_on_its_return() -> None:
    """DISC-002, E.48 #7, ICMP-014: a device in Ping is not discovered; back, it is rule 5.

    A Disabled or Retired device is no target: the runner forgets it, as it does at run
    time, and it keeps its slot when it comes back.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    device = make_device(1)
    runner = _started(device, {device.id: ("192.0.2.1", NEW_KEY)},
                      strategy=ReachabilityStrategy.ICMP_ONLY)  # fmt: skip
    assert runner.due_in(device.id) is None
    assert device.id in runner.read_as  # kept while it is out of discovery
    runner.replan([make_target(device)])
    soon = runner.due_in(device.id)
    assert soon is not None
    assert 0 <= soon < SPREAD
    gone = _started(device, {device.id: ("192.0.2.1", NEW_KEY)},
                    strategy=ReachabilityStrategy.ICMP_ONLY)  # fmt: skip
    gone.replan([])  # Disabled or Retired: no target, so discovery forgets it, as at run time
    assert gone.read_as == {}
    gone.replan([make_target(device)])
    assert gone.due_in(device.id) == _slot(device)


def _store(devices: Sequence[Device], read_as: dict[DeviceId, PolledAs]
           ) -> MetadataUnitOfWorkFactory:  # fmt: skip
    """Store a system read of each listed device, at the address and key given.

    Args:
        devices: The devices.
        read_as: Each read's address and key; a device not listed has no read.

    Returns:
        MetadataUnitOfWorkFactory: The memory store.

    Raises:
        None
    """
    factory = memory_uow_factory(MemoryMetadataStore())
    with factory() as uow:
        for device in devices:
            if (stored := read_as.get(device.id)) is not None:
                read = SetRead(device.id, SYSTEM_SET, NOW, ReadOutcome.COMPLETE,
                               poll_address=stored[0], hid=stored[1])  # fmt: skip
                uow.inventory_values.replace_set(read, (), source="discovery")
        uow.commit()
    return factory


def test_e48_the_start_reads_many_devices_in_one_query(monkeypatch: pytest.MonkeyPatch) -> None:
    """DISC-002, E.48 #7: one read of the store for each 1,000 devices, never one a device.

    Args:
        monkeypatch: Counts the reads and shrinks their bound.

    Returns:
        None

    Raises:
        None
    """
    devices = [make_device(i) for i in range(1, 6)]
    stored: dict[DeviceId, PolledAs] = {d.id: d.polled_as for d in devices[:3]}
    stored[devices[3].id] = ("192.0.2.99", NEW_KEY)
    factory, calls = _store(devices, stored), count_reads(monkeypatch)
    assert read_polled_as(PrimaryInventory(devices), factory) == stored  # devices[4]: no read
    assert calls == [5]
    monkeypatch.setattr(seen, "MAX_DEVICES_PER_READ", 2)
    calls.clear()
    assert read_polled_as(PrimaryInventory(devices), factory) == stored
    assert calls == [2, 2, 1]


def test_e48_only_the_primary_reads_and_a_failure_keeps_the_slots(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """DISC-002, E.48 #7, E.46 #27: a peer reads no sets; a store that fails changes nothing.

    Args:
        caplog: Captures the warning.

    Returns:
        None

    Raises:
        None
    """
    device = make_device(1)
    factory = _store([device], {device.id: ("192.0.2.99", None)})
    peer = _started(device, {})
    asyncio.run(remember_reads(LabInventory([device]), factory, peer))
    assert peer.read_as == {}
    primary = _started(device, {})
    asyncio.run(remember_reads(PrimaryInventory([device]), factory, primary))
    assert primary.read_as == {device.id: ("192.0.2.99", None)}

    def broken() -> MetadataUnitOfWorkFactory:
        """Fail as a metadata database that cannot be opened.

        Args:
            None

        Returns:
            MetadataUnitOfWorkFactory: Never.

        Raises:
            StorageError: Always.
        """
        raise StorageError("metadata.db is locked", retryable=True)

    failing = _started(device, {})
    with caplog.at_level(logging.WARNING):
        asyncio.run(remember_reads(PrimaryInventory([device]),
                                   cast("MetadataUnitOfWorkFactory", broken), failing))  # fmt: skip
    assert failing.read_as == {}
    assert failing.due_in(device.id) == _slot(device)  # each device keeps its slot
    assert "cannot read the stored reads (StorageError)" in caplog.text
    assert "locked" not in caplog.text  # the type alone, as the collector's other warnings


def test_e48_the_start_reads_where_discovery_reads_sets() -> None:
    """E.48 #7, E.46 #27, E.84: each device on a primary; on a peer none without a choice.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert issubclass(SetReadingService, SetReadingInventory)
    peer = PeerInventory(LabInventory([make_device(1)]), new_id(CollectorId))
    assert isinstance(peer, SetReadingInventory)
    assert read_polled_as(peer, memory_uow_factory()) == {}
    assert not peer.reads_sets(make_device(1).id)


def test_e48_the_service_gives_the_runner_its_reads_before_the_first_plan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """DISC-002, E.48 #7: ``CollectorService.run`` remembers the stored reads, then plans.

    Args:
        tmp_path: Test directory.
        monkeypatch: Records the start's steps.

    Returns:
        None

    Raises:
        None
    """
    steps: list[str] = []

    async def remembered(_inventory: object, _factory: object, runner: DiscoveryRunner) -> None:
        """Note that the start gave its own runner the reads.

        Args:
            _inventory: The inventory.
            _factory: The metadata store.
            runner: The runner that keeps the reads.

        Returns:
            None

        Raises:
            None
        """
        steps.append("reads" if isinstance(runner, DiscoveryRunner) else "no runner")

    monkeypatch.setattr(collector_service, "remember_reads", remembered)
    paths = make_root(tmp_path, 161)

    async def scenario() -> int:
        """Start the service, wait for its first plan, then stop it.

        Args:
            None

        Returns:
            int: The exit status.

        Raises:
            None
        """
        service = CollectorService(await build_parts(paths), START)
        planned = service.replanner.replan

        async def replan() -> None:
            """Note the plan, then make it.

            Args:
                None

            Returns:
                None

            Raises:
                None
            """
            steps.append("plan")
            await planned()

        async def first_plan() -> bool:
            """Tell whether the first plan was made.

            Args:
                None

            Returns:
                bool: The state.

            Raises:
                None
            """
            return "plan" in steps

        monkeypatch.setattr(service.replanner, "replan", replan)
        task = asyncio.create_task(service.run())
        assert await wait_until(first_plan, 15)
        service.request_stop()
        return await asyncio.wait_for(task, 20)

    assert asyncio.run(scenario()) == 0
    assert steps[:2] == ["reads", "plan"]
