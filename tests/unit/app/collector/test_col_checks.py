"""A check from one collector and from both, over the real routes of two nodes (MPOS-011, E.85).

Each test asks one node, as the page and the command line do, and lets both
watchers work. Covered: both answers under their own names, one collector
alone, both nodes asked at once, a check while every discovery slot is busy,
and each way in which the other node can fail: then the check says that, and
never that the device is down.

Dependencies:
    pytest; tests.unit.app.collector.two_nodes.

Example:
    $ uv run pytest tests/unit/app/collector/test_col_checks.py
"""

import asyncio
from dataclasses import replace

import pytest

from tests.contract import contract_samples as s
from tests.unit.app.collector.two_nodes import Node, Pair
from vakr.app.collector import partner_work
from vakr.app.collector.partner_work import partner_collector
from vakr.domain.check_answers import CheckAnswer
from vakr.domain.enums import AdminState
from vakr.domain.errors import StorageError
from vakr.domain.ids import CollectorId, OperationId
from vakr.domain.inventory import Device
from vakr.domain.operations import Operation, OperationKind, OperationState
from vakr.domain.paging import PageRequest
from vakr.lifecycle.egress.errors import EgressError
from vakr.operations import CollectorOperations, OperationService, limits
from vakr.replication.client import PartnerError
from vakr.replication.observation_status import ObservationPullStatus, SourceStatus


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    """Follow the other node every 10 ms, and give up after 0.3 s without news.

    Args:
        monkeypatch: Replaces the two tables.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setattr(partner_work, "PACE", dict.fromkeys(OperationKind, 0.01))
    monkeypatch.setattr(partner_work, "PATIENCE", dict.fromkeys(OperationKind, 0.3))


def ask(node: Node, *devices: Device, target: CollectorId | None = None) -> OperationId:
    """Ask a node for a check, as its API does.

    Args:
        node: The node.
        *devices: The devices.
        target: One collector, or ``None`` for both.

    Returns:
        OperationId: The first device's operation.

    Raises:
        None
    """
    service = OperationService(node.kit.fleet.uow, node.kit.fleet.clock)
    done = service.request_many([d.id for d in devices], actor="olivia", kind=OperationKind.CHECK,
                                target_id=target)  # fmt: skip
    return done.queued[0][0].id


def times(op: Operation) -> dict[CollectorId, int | None]:
    """Return the time of each collector's ping.

    Args:
        op: A check that has ended.

    Returns:
        dict[CollectorId, int | None]: By collector; ``None`` where it gave no answer.

    Raises:
        None
    """
    return {a.collector_id: None if a.ping is None else a.ping.rtt_us for a in op.answer}


@pytest.mark.parametrize("asked", ["east", "west"])
def test_mpos_t08_a_check_from_both_has_each_collectors_answer(asked: str) -> None:
    """MPOS-T08, MPOS-011: the primary and the peer both answer for both, each by its own name.

    Args:
        asked: The node that a person asked.

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> None:
        """Ask one node and read both.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        edge = s.device("edge1", credential_ref="lab")
        pair = Pair(edge)
        node, other = (pair.east, pair.west) if asked == "east" else (pair.west, pair.east)
        done = await pair.until_ended(node, ask(node, edge))
        assert done.state is OperationState.SUCCEEDED
        assert times(done) == {pair.east.me: 900, pair.west.me: 61_000}
        assert [a.error for a in done.answer] == [None, None]
        assert (pair.east.own.asked, pair.west.own.asked) == (["edge1"], ["edge1"])
        with other.kit.fleet.uow() as tx:
            (there,) = tx.operations.list_page(PageRequest()).items
            (event,) = tx.audit.list_page(PageRequest()).items[:1]
        assert there.target_id == other.me  # its own part alone, so it asks nobody back
        assert there.requested_by == f"olivia ({asked})"
        assert (event.action, event.actor) == ("device.check", f"olivia ({asked})")

    asyncio.run(scenario())


def test_mpos011_one_collector_alone_and_a_device_that_nobody_polls() -> None:
    """MPOS-011: from one collector only that one sends, and a disabled device can be checked.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> None:
        """Ask east for its own part, then for west's.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        edge = s.device("edge1", own_admin_state=AdminState.DISABLED)
        pair = Pair(edge)
        own = await pair.until_ended(pair.east, ask(pair.east, edge, target=pair.east.me))
        assert times(own) == {pair.east.me: 900}
        assert pair.west.own.asked == []
        assert pair.east.partner.calls == []
        theirs = await pair.until_ended(pair.east, ask(pair.east, edge, target=pair.west.me))
        assert times(theirs) == {pair.west.me: 61_000}
        assert pair.east.own.asked == ["edge1"]

    asyncio.run(scenario())


def test_e85_both_nodes_asked_at_once_do_not_wait_for_each_other() -> None:
    """E.83 #3, E.85: many checks of the same devices on both nodes end, and each has both answers.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> None:
        """Ask both nodes for the same hundred devices.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        devices = [s.device(f"edge{n}", poll_address=f"192.0.2.{n + 1}") for n in range(100)]
        pair = Pair(*devices)
        for node in (pair.east, pair.west):
            ask(node, *devices)
        for node in (pair.east, pair.west):
            with node.kit.fleet.uow() as tx:
                mine = [op for op in tx.operations.queued(limit=500) if op.target_id is None]
            for op in mine:
                done = await pair.until_ended(node, op.id)
                assert len(times(done)) == 2
                assert None not in times(done).values()
        asked = [c for c in pair.east.partner.calls if c.startswith("POST")]
        assert len(asked) == 1  # one request for the hundred

    asyncio.run(scenario())


def test_e85_a_check_does_not_wait_for_a_walk() -> None:
    """E.85: with every discovery slot busy, the rediscovery waits and the check runs.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> None:
        """Queue a rediscovery and a check while no slot is free.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        edge = s.device("edge1", credential_ref="lab")
        pair = Pair(edge)
        pair.east.runner.mine, pair.east.runner.slots = {edge.id}, 0
        service = OperationService(pair.east.kit.fleet.uow, pair.east.kit.fleet.clock)
        walk = service.request_rediscovery(edge.id, actor="olivia").operation
        done = await pair.until_ended(pair.east, ask(pair.east, edge))
        assert done.state is OperationState.SUCCEEDED
        assert pair.east.operation(walk.id).state is OperationState.QUEUED

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("failure", "why"),
    [
        (EgressError("connect", "no route"), "the other node can't be reached: "),
        (PartnerError(404, "not_found", "no such route"), "the other node runs an older release"),
        (PartnerError(401, "unauthenticated", "no live token"), "the other node refused: no live"),
        (PartnerError(502, "", "no error envelope"), "the other node can't be asked: HTTP 502"),
        (EgressError("connect", "x" * 900), "the other node can't be reached: "),
    ],
)
def test_mpos006_trouble_of_the_other_node_is_said_as_such(failure: Exception, why: str) -> None:
    """MPOS-006, MPOS-011: this node's answer stands, and the other's reason is not the device's.

    Args:
        failure: What each request to the other node raises.
        why: How the reason begins.

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> None:
        """Ask for both while the other node fails.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        edge = s.device("edge1")
        pair = Pair(edge)
        pair.east.partner.down = failure
        done = await pair.until_ended(pair.east, ask(pair.east, edge))
        assert done.state is OperationState.SUCCEEDED
        assert times(done) == {pair.east.me: 900, pair.west.me: None}
        west = next(a for a in done.answer if a.collector_id == pair.west.me)
        assert west.error is not None
        assert west.error.startswith(why)

    asyncio.run(scenario())


def test_mpos006_a_silent_collector_there_ends_the_wait() -> None:
    """E.85: where the other node takes the request and nobody runs it, the check ends and says so.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> None:
        """Ask for both while west's collector is stopped.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        edge = s.device("edge1")
        pair = Pair(edge)
        done = await pair.until_ended(pair.east, ask(pair.east, edge), west=False)
        west = next(a for a in done.answer if a.collector_id == pair.west.me)
        assert west.error is not None
        assert "is vakr-collector running there?" in west.error
        # Nobody took it there either, so it expires there after two minutes, and pings nobody.
        clock = pair.west.kit.fleet.clock
        clock.advance(limits.CHECK_PICKUP_LIMIT * 1.01)
        service = OperationService(pair.west.kit.fleet.uow, clock)
        (there,) = service.page(PageRequest()).items
        assert (there.state, there.error) == (OperationState.EXPIRED, limits.CHECK_EXPIRED_REASON)

    asyncio.run(scenario())


def test_e85_an_unknown_device_there_does_not_stop_the_others() -> None:
    """E.85: the peer hears of a new device up to a minute late, and says so for that one alone.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> None:
        """Ask for two devices of which west knows one.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        edge = s.device("edge1")
        fresh = s.device("edge2", poll_address="192.0.2.77")
        pair = Pair(edge)
        pair.east.kit.fleet.add("devices", fresh)
        ask(pair.east, fresh, edge)
        with pair.east.kit.fleet.uow() as tx:
            ops = {op.device_id: op.id for op in tx.operations.queued(limit=10)}
        new = await pair.until_ended(pair.east, ops[fresh.id])
        old = await pair.until_ended(pair.east, ops[edge.id])
        assert None not in times(old).values()
        west = next(a for a in new.answer if a.collector_id == pair.west.me)
        assert west.error == f"no device {fresh.id}"

    asyncio.run(scenario())


def test_e85_an_unexpected_failure_ends_the_check_and_a_store_that_fails_leaves_it_queued(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """E.85: no check stays running for good, which would keep its device from the next one.

    Args:
        monkeypatch: Breaks the own part, then the claim.

    Returns:
        None

    Raises:
        None
    """

    async def broken(_device: Device) -> CheckAnswer:
        """Fail as a defect would.

        Args:
            _device: The device.

        Returns:
            CheckAnswer: Never.

        Raises:
            RuntimeError: Always.
        """
        raise RuntimeError("bug")

    def busy(_self: CollectorOperations, _op: Operation) -> Operation | None:
        """Fail as a locked database does.

        Args:
            _self: The claims.
            _op: The queued check.

        Returns:
            Operation | None: Never.

        Raises:
            StorageError: Always.
        """
        raise StorageError("database is locked", retryable=True)

    async def scenario() -> None:
        """Ask twice.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        edge = s.device("edge1")
        pair = Pair(edge)
        with monkeypatch.context() as patch:
            patch.setattr(pair.east.own, "check", broken)
            done = await pair.until_ended(pair.east, ask(pair.east, edge))
        assert done.state is OperationState.FAILED
        assert done.error == "an error inside the collector (RuntimeError)"
        again = ask(pair.east, edge)
        with monkeypatch.context() as patch:
            patch.setattr(CollectorOperations, "claim", busy)
            assert await pair.east.watcher.pass_once() == 0
        assert pair.east.operation(again).state is OperationState.QUEUED
        done = await pair.until_ended(pair.east, again)
        assert done.state is OperationState.SUCCEEDED

    asyncio.run(scenario())


def test_e85_the_other_nodes_collector_is_the_one_heard_from_last() -> None:
    """E.85, ADR-042: the record of a node that was built again stays, and is not the one meant.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    east, old, new = s.collector("east"), s.collector("west"), s.collector("west-2")
    heard = ObservationPullStatus(sources={
        str(old.id): SourceStatus(newest_ts="2026-10-21T12:00:00+00:00"),
        str(new.id): SourceStatus(newest_ts="2026-10-22T12:00:00+00:00"),
    })  # fmt: skip
    every = (east, old, new)
    assert partner_collector(heard, every, east.id) == new.id
    assert partner_collector(heard, (east, old, replace(new, enabled=False)), east.id) == old.id
    assert partner_collector(None, (east,), east.id) is None
