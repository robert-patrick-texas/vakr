"""Discover now, for a device that only the peer reads, over the real routes (MPOS-010, E.85).

East, the primary, has no discovery of such a device. Its operation goes to
West, whose runner walks the device, and East then takes the walk. Covered: the
way there and back with the counts of what East changed, each way to fail, and
the two limits: a request never goes back, and only a peer takes one.

Dependencies:
    pytest; tests.unit.app.collector.two_nodes.

Example:
    $ uv run pytest tests/unit/app/collector/test_col_walk_elsewhere.py
"""

import asyncio

import pytest

from tests.contract import contract_samples as s
from tests.unit.app.collector.two_nodes import Pair
from vakr.app.collector import partner_work
from vakr.app.collector.discovery_attempt import OK, Attempt
from vakr.discovery.model import DiscoveryResult, SystemFacts
from vakr.domain.collector_choice import CollectorChoice, CollectorMode
from vakr.domain.ids import DeviceId
from vakr.domain.inventory import Device
from vakr.domain.operations import Operation, OperationKind, OperationResult, OperationState
from vakr.inventory.discovery_report import DiscoveryReport
from vakr.operations import OperationService, RefusedError, limits
from vakr.ports.snmp import SnmpStats
from vakr.replication.client import PartnerError

TAKEN = OperationResult(24, new=24, duration_ms=900)
"""What East changed when it took the walk."""


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    """Follow the other node every 10 ms.

    Args:
        monkeypatch: Replaces the two tables.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setattr(partner_work, "PACE", dict.fromkeys(OperationKind, 0.01))
    monkeypatch.setattr(partner_work, "PATIENCE", dict.fromkeys(OperationKind, 5.0))


def read_by_west(mode: CollectorMode = CollectorMode.OFF) -> tuple[Pair, Device]:
    """Build a pair with one device that West alone reads over SNMP.

    Args:
        mode: What East does with it.

    Returns:
        tuple[Pair, Device]: The nodes, and the device as both know it.

    Raises:
        None
    """
    pair = Pair()
    choice = CollectorChoice(pair.east.me, mode, s.T0)
    edge = s.device("edge1", credential_ref="lab", collector_choices=(choice,))
    for node in (pair.east, pair.west):
        node.kit.fleet.add("devices", edge)
    pair.west.runner.mine = {edge.id}
    return pair, edge


def walked(plan: object) -> Attempt:
    """Return how West's walk ends: found, and recorded without any change there.

    Args:
        plan: The plan that West already has.

    Returns:
        Attempt: ``ok``.

    Raises:
        None
    """
    found = DiscoveryResult("edge1", s.T0, s.T0, 0.5, SystemFacts(), (), (), SnmpStats())
    return Attempt(OK, "", found, DiscoveryReport(plan), s.T0)  # ty: ignore[invalid-argument-type]


def asked(pair: Pair, device: Device) -> Operation:
    """Ask East to discover a device, as a person does.

    Args:
        pair: The nodes.
        device: The device.

    Returns:
        Operation: The queued operation.

    Raises:
        None
    """
    service = OperationService(pair.east.kit.fleet.uow, pair.east.kit.fleet.clock)
    return service.request_rediscovery(device.id, actor="olivia").operation


@pytest.mark.parametrize("mode", [CollectorMode.OFF, CollectorMode.PING])
def test_mpos010_discover_now_goes_to_the_peer_and_its_walk_comes_back(mode: CollectorMode) -> None:
    """MPOS-010, E.85: West walks, East takes the walk, and the counts are East's.

    Args:
        mode: What East does with the device.

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> None:
        """Ask East, and let both watchers pass.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        pair, edge = read_by_west(mode)
        pair.west.runner.outcome = walked(None)
        taken: list[DeviceId] = []

        async def take(device_id: DeviceId) -> OperationResult | None:
            """Take the walk.

            Args:
                device_id: The device.

            Returns:
                OperationResult | None: The counts.

            Raises:
                None
            """
            taken.append(device_id)
            return TAKEN

        assert pair.east.watcher.elsewhere is not None
        pair.east.watcher.elsewhere.take_walk = take
        done = await pair.until_ended(pair.east, asked(pair, edge).id)
        assert (done.state, done.result) == (OperationState.SUCCEEDED, TAKEN)
        assert taken == [edge.id]
        assert pair.west.runner.walked == [edge.id]
        assert pair.east.runner.walked == []

    asyncio.run(scenario())


def test_mpos010_each_way_to_fail_ends_the_operation_with_the_reason() -> None:
    """MPOS-006, MPOS-010: the peer's own reason, a node that is down, and a walk that did not come.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> None:
        """Ask East three times.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        pair, edge = read_by_west()
        silent = await pair.until_ended(pair.east, asked(pair, edge).id)
        assert (silent.state, silent.error) == (OperationState.FAILED, "the agent did not answer")

        async def nothing(_device: DeviceId) -> OperationResult | None:
            """Find no walk.

            Args:
                _device: The device.

            Returns:
                OperationResult | None: ``None``.

            Raises:
                None
            """
            return None

        pair.west.runner.outcome = walked(None)
        assert pair.east.watcher.elsewhere is not None
        pair.east.watcher.elsewhere.take_walk = nothing
        lost = await pair.until_ended(pair.east, asked(pair, edge).id)
        assert lost.state is OperationState.FAILED
        assert lost.error is not None
        assert lost.error.startswith("the other node walked the device")
        pair.east.partner.down = PartnerError(503, "unavailable", "starting")
        down = await pair.until_ended(pair.east, asked(pair, edge).id)
        assert down.error == "the other node refused: starting"

    asyncio.run(scenario())


def test_mpos010_a_device_that_east_reads_stays_here() -> None:
    """E.85: with no choice, and for a request with a target, nothing goes to the other node.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> None:
        """Ask East for a device that nobody chose anything for and that it has no plan of.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        edge = s.device("edge1", credential_ref="lab")
        pair = Pair(edge)
        done = await pair.until_ended(pair.east, asked(pair, edge).id)
        assert done.error == limits.NOT_HERE_REASON
        chosen, other = read_by_west()
        service = OperationService(chosen.east.kit.fleet.uow, chosen.east.kit.fleet.clock)
        batch = service.request_many([other.id], actor="olivia", target_id=chosen.east.me)
        aimed = await chosen.until_ended(chosen.east, batch.queued[0][0].id)
        assert aimed.error == limits.NOT_HERE_REASON
        assert pair.east.partner.calls == chosen.east.partner.calls == []

    asyncio.run(scenario())


def test_e85_only_a_peer_walks_for_the_other_node_and_only_its_own_collector_answers() -> None:
    """E.85 (3.6): the token makes a node check a device that it knows, and a peer walk one.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    edge = s.device("edge1", credential_ref="lab")
    pair = Pair(edge)
    body = {"kind": "rediscovery", "devices": [str(edge.id)], "requested_by": "olivia"}
    with pytest.raises(PartnerError, match="only a peer") as refused:
        pair.west.partner.post_json("operations", body)
    assert refused.value.status == 409
    other = body | {"kind": "check", "collector": str(pair.west.me)}
    with pytest.raises(PartnerError, match="not this node's"):
        pair.west.partner.post_json("operations", other)
    # A person's own operation on that node is not for the other one to read.
    service = OperationService(pair.east.kit.fleet.uow, pair.east.kit.fleet.clock)
    mine = service.request_many([edge.id], actor="olivia", kind=OperationKind.CHECK).queued[0][0]
    assert pair.west.partner.get_json("operations", {"id": [str(mine.id)]}) == {"operations": []}
    pair.east.kit.context.observations = None
    with pytest.raises(PartnerError, match="no collector yet"):
        pair.west.partner.post_json("operations", body | {"kind": "check"})


def test_mpos010_a_device_that_no_collector_reads_is_refused_at_once() -> None:
    """DISC-003, MPOS-010: Off here and Ping only there leaves nothing to discover.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    pair = Pair()
    both = (CollectorChoice(pair.east.me, CollectorMode.OFF, s.T0),
            CollectorChoice(pair.west.me, CollectorMode.PING, s.T0))  # fmt: skip
    edge = s.device("edge1", credential_ref="lab", collector_choices=both)
    pair.east.kit.fleet.add("devices", edge)
    with pytest.raises(RefusedError, match="edge1 is not On at any collector"):
        asked(pair, edge)
