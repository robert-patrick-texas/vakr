"""The peer walks the devices that the primary does not read, soon and again (MPOS-010, E.84).

Dependencies:
    tests.unit.replication.walk_testkit: Two nodes and one device.
    tests.simulators.snmp.simlab: The in-process agent.

Example:
    $ uv run pytest tests/unit/app/collector/test_peer_inventory.py
"""

import asyncio
import threading
from collections.abc import Collection
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import cast

import pytest

from tests.simulators.snmp.iosxe_dataset import router
from tests.simulators.snmp.simlab import FAST, lab
from tests.unit.app.collector.col_fakes import make_target
from tests.unit.replication.walk_testkit import NOW, UP, TwoNodes, discovery
from vakr.app.collector.discovery import DiscoveryRunner
from vakr.app.collector.discovery_attempt import FAILED, OK, Attempt, attempt
from vakr.app.collector.discovery_sets import system_set
from vakr.app.collector.discovery_start import remember_reads
from vakr.app.collector.peer_inventory import PeerInventory
from vakr.app.collector.plans import PlanBook
from vakr.app.collector.timings import ServiceTimings
from vakr.collectors.snmp import PollPlan
from vakr.collectors.snmp.config import SnmpConfig
from vakr.domain.collector_choice import CollectorMode, chosen
from vakr.domain.ids import DeviceId
from vakr.domain.object_sets import SYSTEM_SET
from vakr.ports.snmp import SnmpSessionFactory
from vakr.replication.walk_store import FOLDER, WalkStore

SPREAD = ServiceTimings().discovery_spread_s
HOUR = 3600.0


def _runner(nodes: TwoNodes, peer: PeerInventory) -> DiscoveryRunner:
    """Start the discovery of West's collector, with a plan of the device from an earlier run.

    Args:
        nodes: The two nodes.
        peer: West's inventory.

    Returns:
        DiscoveryRunner: The runner, before its first re-plan.

    Raises:
        None
    """
    plans = PlanBook()
    plans.adopt(nodes.device.id, PollPlan(()), NOW)
    factory = cast("SnmpSessionFactory", None)  # no session is opened here
    runner = DiscoveryRunner(peer, factory, plans, nodes.clock, ServiceTimings(), "vakr-west")
    asyncio.run(remember_reads(peer, nodes.at_west, runner))
    return runner


def _due(nodes: TwoNodes, peer: PeerInventory, runner: DiscoveryRunner) -> float:
    """Plan again as West's collector does, and return when the device is walked.

    Args:
        nodes: The two nodes.
        peer: West's inventory.
        runner: Its discovery.

    Returns:
        float: Seconds from now.

    Raises:
        None
    """
    runner.replan([make_target(d) for d in peer.devices()])
    due = runner.due_in(nodes.device.id)
    assert due is not None
    return due


def test_mpos010_without_a_choice_a_peer_works_as_before(tmp_path: Path) -> None:
    """ADR-024, E.84: no set is read, no walk is kept, and the device waits for its daily slot.

    Args:
        tmp_path: West's state directory.

    Returns:
        None

    Raises:
        None
    """
    nodes = TwoNodes(tmp_path, CollectorMode.ON)
    assert nodes.device.collector_choices == ()
    assert _due(nodes, nodes.peer, _runner(nodes, nodes.peer)) > SPREAD
    assert not nodes.peer.reads_sets(nodes.device.id)
    nodes.walk(Gi1=UP)
    assert not (tmp_path / FOLDER).exists()


def test_mpos010_the_choice_brings_a_walk_within_the_spread(tmp_path: Path) -> None:
    """MPOS-010, E.84 #3: soon after the choice, once; then daily; a failure backs off.

    Args:
        tmp_path: West's state directory.

    Returns:
        None

    Raises:
        None
    """
    nodes = TwoNodes(tmp_path, CollectorMode.ON)
    runner = _runner(nodes, nodes.peer)
    assert _due(nodes, nodes.peer, runner) > SPREAD
    off = chosen((), nodes.east.id, CollectorMode.OFF, NOW)
    nodes.change(nodes.at_west, collector_choices=off)  # as the copy of the metadata brings it
    soon = _due(nodes, nodes.peer, runner)
    assert 0 <= soon < SPREAD
    assert _due(nodes, nodes.peer, runner) == soon  # the next re-plan keeps it
    target = make_target(nodes.device)
    for _ in range(6):
        runner._settle(target, Attempt(FAILED, "the agent did not answer"))
    backed_off = runner.due_in(nodes.device.id)
    assert backed_off is not None
    assert backed_off > SPREAD
    assert _due(nodes, nodes.peer, runner) == backed_off  # one try an hour, not one a minute
    nodes.walk(Gi1=UP)
    runner._settle(target, Attempt(OK))
    assert _due(nodes, nodes.peer, runner) > HOUR


def test_mpos010_a_restart_forgets_no_walk_that_is_due(tmp_path: Path) -> None:
    """E.84 #3: a start without a kept walk walks soon; one with a walk waits for the slot.

    Args:
        tmp_path: West's state directory.

    Returns:
        None

    Raises:
        None
    """
    nodes = TwoNodes(tmp_path)
    peer = nodes.start_peer()
    assert _due(nodes, peer, _runner(nodes, peer)) < SPREAD
    nodes.walk(Gi1=UP)
    peer = nodes.start_peer()
    assert _due(nodes, peer, _runner(nodes, peer)) > SPREAD


def test_mpos010_a_walk_from_before_the_choice_is_made_again(tmp_path: Path) -> None:
    """E.84 #3: it read no sets, so it is not kept; its success does not wait for a day.

    Args:
        tmp_path: West's state directory.

    Returns:
        None

    Raises:
        None
    """
    nodes = TwoNodes(tmp_path)
    runner = _runner(nodes, nodes.peer)
    _due(nodes, nodes.peer, runner)
    nodes.peer.record_discovery(nodes.device.id, discovery(NOW, {"Gi1": UP}), NOW)
    assert nodes.store.newest() == {}
    runner._settle(make_target(nodes.device), Attempt(OK))
    due = runner.due_in(nodes.device.id)
    assert due is not None
    assert due < SPREAD


def test_e84_a_walk_kept_during_a_replan_counts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.84 #3: a discovery ends while a re-plan lists the walks; its device is not walked again.

    Args:
        tmp_path: West's state directory.
        monkeypatch: Ends the discovery right after the list was read.

    Returns:
        None

    Raises:
        None
    """
    nodes, real = TwoNodes(tmp_path), WalkStore.retain
    nodes.peer.devices()
    found = discovery(NOW, {"Gi1": UP})
    nodes.peer.record_sets(nodes.device.id, (system_set(nodes.device, found),), ())
    walker = threading.Thread(
        target=nodes.peer.record_discovery, args=(nodes.device.id, found, NOW)
    )

    def retain(store: WalkStore, devices: Collection[DeviceId]) -> frozenset[DeviceId]:
        """List the walks, and let the discovery end before the answer is used.

        Args:
            store: The store.
            devices: The devices.

        Returns:
            frozenset[DeviceId]: Those with a walk, as they were before.

        Raises:
            None
        """
        kept = real(store, devices)
        walker.start()
        walker.join(0.3)  # it waits for the re-plan now
        return kept

    monkeypatch.setattr(WalkStore, "retain", retain)
    nodes.peer.devices()
    walker.join()
    assert set(nodes.store.newest()) == {nodes.device.id}
    assert nodes.peer.unwalked == frozenset()


@pytest.mark.parametrize("mode", [CollectorMode.ON, CollectorMode.OFF])
def test_mpos010_a_real_discovery_is_kept_for_the_primary(
    tmp_path: Path, mode: CollectorMode
) -> None:
    """MPOS-010, DISC-001: West walks an agent over SNMP; East gets each interface from the walk.

    Args:
        tmp_path: West's state directory.
        mode: What East asks of the device.

    Returns:
        None

    Raises:
        None
    """
    nodes, spec = TwoNodes(tmp_path, mode), router(1)
    device = replace(nodes.device, poll_address="127.0.0.1", credential_ref=spec.name)
    for factory in (nodes.at_east, nodes.at_west):
        nodes.change(factory, poll_address="127.0.0.1", credential_ref=spec.name)
    nodes.peer.devices()

    async def scenario() -> Attempt:
        """Discover the simulated router as the peer does.

        Args:
            None

        Returns:
            Attempt: How it ended.

        Raises:
            None
        """
        async with lab([spec]) as sim:
            config = SnmpConfig(sim.port, FAST, timedelta(days=1), timedelta(days=7))
            return await attempt(nodes.peer, sim.factory, nodes.clock, config, device)

    done = asyncio.run(scenario())
    assert done.ok
    assert done.report is not None
    assert not any(i.collect for i in done.report.plan.interfaces)  # East names them first
    nodes.pull()
    assert done.found is not None
    taken = {} if mode is CollectorMode.ON else {i.if_name for i in done.found.interfaces}
    assert set(nodes.ports()) == set(taken)
    assert (SYSTEM_SET in nodes.sets()) is (mode is CollectorMode.OFF)
