"""Each collector obeys what a person chose for it: On, Ping only or Off (MPOS-009, E.84).

Dependencies:
    tests.integration.collector.collector_lab: The lab inventory and a relocated install.
    vakr.scheduler.targets, vakr.app.collector: The code under test.

Example:
    $ uv run pytest tests/unit/app/collector/test_collector_choice.py
"""

import asyncio
from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest

from tests.integration.collector.collector_lab import LabInventory, lab_device, make_root
from tests.unit.app.collector.col_fakes import CID, T0, iface, make_device
from tests.unit.scheduler.sched_fakes import settings
from vakr.adapters.memory import memory_uow_factory
from vakr.app.collector import inventory as inventory_seam
from vakr.app.collector.baselines import BaselineStore
from vakr.app.collector.discovery import DiscoveryRunner
from vakr.app.collector.discovery_due import discoverable
from vakr.app.collector.once import poll_once
from vakr.app.collector.plans import PlanBook
from vakr.app.collector.preflight import PreflightError
from vakr.app.collector.replan import Replanner
from vakr.app.collector.timings import ServiceTimings
from vakr.collectors.snmp import PollPlan
from vakr.collectors.snmp.plan import InterfacePlan
from vakr.collectors.snmp.stage1 import InterfaceStatus, Stage1Result
from vakr.domain.collector_choice import CollectorMode, chosen
from vakr.domain.enums import AdminState, IfAdminStatus, IfOperStatus, ReachabilityStrategy
from vakr.domain.ids import CollectorId, PollId, WorkerId, new_id
from vakr.domain.inventory import Device
from vakr.domain.quality import Quality
from vakr.ports.clock import SystemClock
from vakr.ports.snmp import SnmpSessionFactory, SnmpStats
from vakr.scheduler.admission import Miss, MissReason
from vakr.scheduler.driver import Scheduler, SchedulerIds
from vakr.scheduler.outbox import Outbox
from vakr.scheduler.plan import Slot
from vakr.scheduler.records import missed_result
from vakr.scheduler.steps import PollSteps
from vakr.scheduler.targets import PollDefaults, target_for

OTHER = new_id(CollectorId)
ICMP_ONLY = ReachabilityStrategy.ICMP_ONLY


def _chosen(device: Device, collector: CollectorId, mode: CollectorMode) -> Device:
    """Return a device with one collector's mode chosen.

    Args:
        device: The device.
        collector: The collector.
        mode: Its mode.

    Returns:
        Device: The device with the choice.

    Raises:
        None
    """
    return replace(device, collector_choices=chosen(device.collector_choices, collector, mode, T0))


def test_mpos009_off_sends_nothing_and_ping_only_takes_the_path_of_the_ping_state() -> None:
    """MPOS-009, E.84 #1: each collector obeys its own choice; the other's changes nothing.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    device, defaults = make_device(1), PollDefaults()
    plain = target_for(device, defaults, CID)
    assert plain is not None
    assert (plain.strategy, plain.ping, discoverable(plain)) == (defaults.strategy, False, True)
    assert target_for(_chosen(device, CID, CollectorMode.OFF), defaults, CID) is None
    other = target_for(_chosen(device, OTHER, CollectorMode.OFF), defaults, CID)
    assert other is not None
    assert (other.strategy, other.ping) == (plain.strategy, False)
    pings = target_for(_chosen(device, CID, CollectorMode.PING), defaults, CID)
    assert pings is not None
    assert (pings.strategy, pings.ping, discoverable(pings)) == (ICMP_ONLY, True, False)
    missed = missed_result(Miss(Slot(pings, 0), MissReason.DRAINING), CID, T0)
    assert Quality.PING in missed.poll.quality  # the gaps report reads it (E.35)


@pytest.mark.parametrize("mode", list(CollectorMode))
def test_mpos009_the_state_of_the_device_goes_first(mode: CollectorMode) -> None:
    """MPOS-009, ADR-040: Disabled sends nothing, and Ping no SNMP, whatever was chosen.

    Args:
        mode: The choice for this collector.

    Returns:
        None

    Raises:
        None
    """
    off = _chosen(make_device(1, own_admin_state=AdminState.DISABLED), CID, mode)
    assert target_for(off, PollDefaults(), CID) is None
    ping = target_for(
        _chosen(make_device(1, own_admin_state=AdminState.PING), CID, mode), PollDefaults(), CID
    )
    assert (ping is None) is (mode is CollectorMode.OFF)
    assert ping is None or ping.strategy is ICMP_ONLY


def _stage1(oper: IfOperStatus) -> Stage1Result:
    """Build a Stage 1 of one port that is enabled.

    Args:
        oper: Its oper status.

    Returns:
        Stage1Result: The result.

    Raises:
        None
    """
    stats = SnmpStats(requests=1, responses=1, timeouts=0, retries=0)
    return Stage1Result(T0, 0.0, 100, (InterfaceStatus(1, IfAdminStatus.UP, oper),), stats)


def test_mpos009_a_replan_follows_the_choice() -> None:
    """MPOS-009, E.84 #2, #6: Off leaves the schedule, keeps its plan read, and forgets its ports.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    device = make_device(1)
    inventory = LabInventory([device])
    asked: list[object] = []
    plan = PollPlan((InterfacePlan(1, iface(1)),))

    def poll_plan(device_id: object) -> PollPlan:
        """Answer the plan, and note who asked.

        Args:
            device_id: The device.

        Returns:
            PollPlan: The plan.

        Raises:
            None
        """
        asked.append(device_id)
        return plan

    inventory.poll_plan = poll_plan
    clock, plans = SystemClock(), PlanBook()
    scheduler = Scheduler(clock, settings(), SchedulerIds(CID, new_id(WorkerId)),
                          cast("PollSteps", None), Outbox(10, clock))  # fmt: skip
    discovery = DiscoveryRunner(inventory, cast("SnmpSessionFactory", None), plans, clock,
                                ServiceTimings(), "lab")  # fmt: skip
    replanner = Replanner(inventory, scheduler, discovery, plans, BaselineStore(),
                          memory_uow_factory(), clock, None)  # fmt: skip
    ids, up = (new_id(PollId), CID, device.id), _stage1(IfOperStatus.UP)

    def planned(mode: CollectorMode) -> tuple[int, bool]:
        """Plan again after a choice for this collector.

        Args:
            mode: The mode.

        Returns:
            tuple[int, bool]: Devices scheduled, and whether this one is discovered.

        Raises:
            None
        """
        inventory.items = (_chosen(inventory.items[0], CID, mode),)
        return asyncio.run(replanner.replan()), discovery.due_in(device.id) is not None

    assert planned(CollectorMode.ON) == (1, True)
    assert [r.baseline for r in replanner.status.observe(ids, plan, up)] == [True]
    assert replanner.status.observe(ids, plan, up) == ()
    asked.clear()
    assert planned(CollectorMode.OFF) == (0, False)
    assert asked == [device.id]  # its rules' tiers are still worked out (E.52)
    assert replanner.unread == {device.id}  # the pull takes its ports from the other node (E.84)
    replanner.status.observe(ids, plan, up)  # a poll that was under way at the choice
    assert planned(CollectorMode.ON) == (1, True)
    assert replanner.unread == frozenset()
    assert [r.baseline for r in replanner.status.observe(ids, plan, up)] == [True]
    assert planned(CollectorMode.PING) == (1, False)


def test_mpos009_once_says_that_the_collector_is_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """MPOS-009, E.84 #1: ``vakr collector once`` sends nothing, and names the check.

    Args:
        tmp_path: Test directory.
        monkeypatch: Puts the lab inventory behind the seam.

    Returns:
        None

    Raises:
        None
    """
    paths = make_root(tmp_path, 161)
    device = lab_device("edge1", 1)
    lab = LabInventory([device])

    def source(context: inventory_seam.InventoryContext) -> LabInventory:
        """Turn the device off for the collector that asks.

        Args:
            context: Names the collector.

        Returns:
            LabInventory: The inventory.

        Raises:
            None
        """
        lab.items = (_chosen(device, context.collector.id, CollectorMode.OFF),)
        return lab

    monkeypatch.setattr(inventory_seam, "INVENTORY_FACTORY", source)
    with pytest.raises(PreflightError) as refused:
        asyncio.run(poll_once(paths, "edge1", development=True))
    assert "edge1 is Off for the collector" in refused.value.message
    assert "`vakr device check edge1`" in refused.value.message
