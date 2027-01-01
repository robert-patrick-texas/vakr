"""The collector of a node whose record is retired: it polls nothing and says so (MPOS-012, E.89).

Dependencies:
    pytest; the two nodes and the stores of the collector's tests.

Example:
    $ uv run pytest tests/unit/app/collector/test_col_retired.py
"""

import asyncio
import logging
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tests.contract import contract_samples as s
from tests.integration.collector.collector_lab import wait_until
from tests.unit.app.collector.test_col_checks import ask, quick, times
from tests.unit.app.collector.test_col_service import FAST, root
from tests.unit.app.collector.two_nodes import Node, Pair
from tests.unit.query.query_testkit import NOW, Fleet
from vakr.app.collector import replication_loop
from vakr.app.collector.build import build_parts
from vakr.app.collector.checks import RETIRED
from vakr.app.collector.identity import load_identity, resolve_identity
from vakr.app.collector.once import poll_once
from vakr.app.collector.peer_inventory import PeerInventory
from vakr.app.collector.preflight import PreflightError
from vakr.app.collector.service import CollectorService
from vakr.app.collector.walk_elsewhere import Walker
from vakr.auth.collector_tokens import end
from vakr.auth.replication_tokens import ReplicationTokenService
from vakr.domain.catalog import Collector
from vakr.domain.collector_choice import CollectorMode, chosen
from vakr.domain.collector_retirement import restored, retired
from vakr.domain.ids import CollectorId, new_id
from vakr.domain.operations import OperationState
from vakr.domain.replication import CALLER_HEADER
from vakr.inventory.service import InventoryService
from vakr.policy.rules import Policy
from vakr.replication.client import _failure
from vakr.replication.metadata_pull import PullError, RetiredError
from vakr.replication.walks import handed_over

__all__ = ["quick"]
OFF = CollectorMode.OFF


def change(factory: Any, record: Collector) -> Collector:
    """Store a changed collector.

    Args:
        factory: Opens units of work.
        record: The collector.

    Returns:
        Collector: The stored record.

    Raises:
        None
    """
    with factory() as uow:
        stored = uow.collectors.update(record, writer=record.managed_by)
        uow.commit()
    return stored


def gone(collector: Collector) -> Collector:
    """Return a collector as it is once it is retired.

    Args:
        collector: The collector.

    Returns:
        Collector: The record to store.

    Raises:
        None
    """
    return retired(collector, NOW, NOW.date(), ())


def test_mpos012_it_has_no_device_to_poll_and_says_so_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """MPOS-012, 6.2: the change counter moves, so it plans anew, and a restore brings all back.

    Args:
        caplog: Captures the log.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    west = fleet.collectors["west"]
    fleet.device("r1", collector_choices=chosen((), west.id, CollectorMode.PING, NOW))
    service = InventoryService(fleet.uow, west.id, Policy(), fleet.clock)
    peer = PeerInventory(service, west.id)
    before, devices = service.change_counter(), peer.devices()
    assert [d.name for d in devices] == ["r1"]
    with caplog.at_level(logging.INFO):
        stored = change(fleet.uow, gone(west))
        assert service.change_counter() == before + 1
        assert (peer.devices(), peer.devices()) == ((), ())
        change(fleet.uow, restored(stored))
        assert service.change_counter() == before + 2
        assert (peer.devices(), peer.devices()) == (devices, devices)
    assert [getattr(r, "event_id", None) for r in caplog.records] == [
        "collector.retired", "collector.restored"]  # fmt: skip


def test_mpos012_a_choice_for_a_retired_collector_hands_no_device_over() -> None:
    """MPOS-012, MPOS-010: the new node West keeps no walk because the old one was Off.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    old = fleet.collectors["west"]
    device = fleet.device("r1", collector_choices=chosen((), old.id, OFF, NOW))
    change(fleet.uow, gone(old))
    new = fleet.add("collectors", s.collector("west"))
    assert handed_over(device, new.id)
    (seen,) = InventoryService(fleet.uow, new.id, Policy(), fleet.clock).devices()
    assert (seen.collector_choices, handed_over(seen, new.id)) == ((), False)


def test_mpos012_a_node_does_not_register_itself_anew(tmp_path: Path) -> None:
    """MPOS-012, MPOL-006: its ID finds the record; a node without one gets a record of its own.

    Args:
        tmp_path: Test directory.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east",))
    west = resolve_identity(fleet.uow, tmp_path / "old", "west", "west")
    stored = change(fleet.uow, gone(west))
    assert resolve_identity(fleet.uow, tmp_path / "old", "west", "west") == stored
    again = resolve_identity(fleet.uow, tmp_path / "new", "west", "west")
    assert (again.id != west.id, again.name, again.enabled) == (True, "west", True)
    assert load_identity(tmp_path / "old/collector/identity.json") == west.id


def test_mpos012_once_says_that_the_collector_is_retired(tmp_path: Path) -> None:
    """MPOS-012: ``vakr collector once`` sends nothing from there.

    Args:
        tmp_path: Test directory.

    Returns:
        None

    Raises:
        None
    """
    from vakr.adapters.sqlite.metadata import SqliteMetadataStore, sqlite_uow_factory

    paths = root(tmp_path)
    meta = SqliteMetadataStore(paths.state_dir / "metadata.db")
    factory = sqlite_uow_factory(meta)
    change(factory, gone(resolve_identity(factory, paths.state_dir, "e2e-east", "east")))
    meta.close()
    with pytest.raises(PreflightError, match=r"is retired, so it polls nothing; `vakr collector"):
        asyncio.run(poll_once(paths, "r1", development=True))


def test_mpos012_a_running_collector_stops_polling_and_starts_again(tmp_path: Path) -> None:
    """MPOS-012, 6.2: retired while it runs, as its node hears it with the copy; no restart.

    Args:
        tmp_path: Test directory.

    Returns:
        None

    Raises:
        None
    """
    paths = root(tmp_path)

    async def scenario() -> None:
        """Run the service, retire its collector, and restore it.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        service = CollectorService(await build_parts(paths), FAST)
        factory, own = service.parts.uow_factory, service.parts.collector
        with factory() as uow:
            uow.devices.add(s.device("r1", poll_address="127.0.0.1", poll_interval_s=3600,
                                     tags=frozenset(), groups=frozenset()))  # fmt: skip
            uow.commit()
        task = asyncio.create_task(service.run())

        async def planned(interval_s: int | None) -> bool:
            """Wait until the plan has the device, or no device.

            Args:
                interval_s: The device's interval; ``None`` for a plan without any device.

            Returns:
                bool: False after 10 s.

            Raises:
                None
            """

            async def so() -> bool:
                """Look at the plan.

                Args:
                    None

                Returns:
                    bool: Whether it is so now.

                Raises:
                    None
                """
                plan = service.replanner
                return plan.replans > 0 and plan.shortest_interval_s == interval_s

            return await wait_until(so, 10)

        assert await planned(3600)
        stored = await asyncio.to_thread(change, factory, gone(own))
        assert await planned(None)
        await asyncio.to_thread(change, factory, restored(stored))
        assert await planned(3600)
        service.request_stop()
        assert await asyncio.wait_for(task, 20) == 0

    asyncio.run(scenario())


def retire_west(pair: Pair, *nodes: Node) -> None:
    """Retire West as some nodes know it.

    Args:
        pair: The nodes.
        *nodes: Those that have heard of it.

    Returns:
        None

    Raises:
        None
    """
    for node in nodes:
        with node.kit.fleet.uow() as uow:
            west = uow.collectors.get(pair.west.me)
        assert west is not None
        change(node.kit.fleet.uow, gone(west))


@pytest.mark.usefixtures("quick")
def test_mpos012_a_check_from_every_collector_leaves_it_out() -> None:
    """MPOS-012, MPOS-011: on both nodes; a check of it alone says why it has no answer.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> None:
        """Ask both nodes.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        edge, other = s.device("edge1", credential_ref="lab"), s.device("edge2")
        pair = Pair(edge, other)
        retire_west(pair, pair.east, pair.west)
        done = await pair.until_ended(pair.east, ask(pair.east, edge))
        assert (done.state, times(done)) == (OperationState.SUCCEEDED, {pair.east.me: 900})
        assert pair.west.own.asked == []
        done = await pair.until_ended(pair.west, ask(pair.west, edge))
        assert times(done) == {pair.east.me: 900}
        done = await pair.until_ended(pair.west, ask(pair.west, other, target=pair.west.me))
        assert [a.error for a in done.answer] == [RETIRED]
        assert pair.west.own.asked == []

    asyncio.run(scenario())


def test_mpos012_a_retired_collector_walks_nothing() -> None:
    """MPOS-012, MPOS-010: Discover now goes to the other node, or to nobody.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    edge = s.device("edge1", credential_ref="lab")
    pair = Pair(edge)
    op = pair.west.operation(ask(pair.west, edge))
    assert pair.west.watcher.elsewhere is not None
    assert pair.west.watcher.elsewhere.walker(op) is Walker.HERE
    retire_west(pair, pair.west)
    assert pair.west.watcher.elsewhere.walker(op) is Walker.THERE


def test_mpos013_a_node_whose_token_ended_learns_that_it_is_retired(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """MPOS-012, MPOS-013, E.90 #8: no copy comes any more, and yet it polls nothing.

    Args:
        tmp_path: The state of the node West.
        monkeypatch: Gives West a client that asks the API of East.

    Returns:
        None

    Raises:
        None
    """
    pair = Pair(s.device("edge1", credential_ref="lab"))
    east, west = pair.east.kit, pair.west.kit
    service = ReplicationTokenService(east.fleet.uow, east.fleet.clock)
    for held in service.tokens():  # those of the two nodes' own clients
        service.revoke(held.id, actor="root")
    token, caller = service.create("west", actor="root").token, [pair.west.me]
    east.fleet.clock.advance(timedelta(seconds=1))
    inventory = InventoryService(west.fleet.uow, pair.west.me, Policy(), west.fleet.clock)

    class Asks:
        """West's client."""

        base_url = "https://vakr-east.example.net"

        def get_json(self, path: str, query: Any = None) -> Any:
            """Ask East over its own route, with West's token.

            Args:
                path: The endpoint.
                query: Unused.

            Returns:
                Any: The answer.

            Raises:
                PartnerError: For a refusal, as the real client.
            """
            bearer = {"Authorization": f"Bearer {token.reveal()}", CALLER_HEADER: str(caller[0])}
            answer = east.client().get(f"/api/v1/replication/{path}", params=query, headers=bearer)
            if answer.status_code != 200:
                raise _failure(answer.status_code, answer.content)
            return answer.json()

    monkeypatch.setattr(replication_loop, "partner_client", lambda _parts: Asks())
    parts = SimpleNamespace(
        paths=SimpleNamespace(state_dir=tmp_path), uow_factory=west.fleet.uow, config=None,
        collector=SimpleNamespace(id=pair.west.me))  # fmt: skip
    node = SimpleNamespace(parts=parts, clock=west.fleet.clock)
    (tmp_path / "replication").mkdir()
    with east.fleet.uow() as uow:
        record = uow.collectors.get(pair.west.me)
        assert record is not None
        stored = uow.collectors.update(gone(record), writer=record.managed_by)
        assert end(uow, stored, actor="root", now=east.fleet.clock.now_utc())
        uow.commit()
    assert [d.name for d in inventory.devices()] == ["edge1"]
    with pytest.raises(RetiredError, match="403 collector_retired: the collector"):
        replication_loop._pull(node)
    assert inventory.devices() == ()
    with pytest.raises(RetiredError):  # each minute again, and nothing more changes
        replication_loop._pull(node)
    caller[0] = new_id(CollectorId)  # a node that was built again, in use, with the old token
    with pytest.raises(PullError, match="401 unauthenticated") as other:
        replication_loop._pull(node)
    assert not isinstance(other.value, RetiredError)
    caller[0] = pair.west.me
    change(east.fleet.uow, restored(stored))
    with pytest.raises(PullError, match="401 unauthenticated"):  # the token stays ended
        replication_loop._pull(node)
    with west.fleet.uow() as uow:
        here = uow.collectors.get(pair.west.me)
    assert here is not None
    assert here.version == record.version + 1
