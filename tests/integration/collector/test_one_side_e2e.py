"""A device that only West reads, over two real collectors (MPOS-009, MPOS-010, E.84).

East, the primary, and West, its peer, run as their services do: real databases,
SNMP against the in-process simulator, and ping to loopback. Only HTTPS between
them is a fake: each pull reads the other node's real API source through a JSON
round trip. MPOS-T07 does the same with two packaged nodes.

Dependencies:
    tests.integration.collector.collector_lab: Roots, parts, waits.
    tests.unit.replication: The fake ends of a pull.

Example:
    $ uv run pytest tests/integration/collector/test_one_side_e2e.py
"""

import asyncio
import json
from collections.abc import Iterable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from tests.integration.collector.collector_lab import (
    icmp_unavailable,
    lab_device,
    make_root,
    wait_until,
)
from tests.integration.collector.test_collector_e2e import Run, polls, samples, start
from tests.simulators.snmp.iosxe_dataset import router
from tests.simulators.snmp.simlab import Lab, lab
from tests.simulators.snmp.snmprec import Record
from tests.unit.replication.obs_testkit import FakePartner
from tests.unit.replication.repl_testkit import FakePrimary
from vakr.api.schemas_operations import OperationOut
from vakr.app.api.replication_feed import observation_source
from vakr.app.collector import observation_loop, replication_loop
from vakr.cli import node_support
from vakr.credentials.secret import Secret
from vakr.discovery.mib import IF_COLUMNS
from vakr.domain.collector_choice import CollectorMode, chosen
from vakr.domain.enums import InterfaceLifecycle
from vakr.domain.ids import DeviceId, InterfaceId, OperationId
from vakr.domain.interfaces import Interface
from vakr.domain.operations import Operation, OperationKind
from vakr.inventory.reads import device_interfaces
from vakr.operations import OperationService
from vakr.query import to_jsonable
from vakr.replication.walk_store import FOLDER

ICMP_SKIP = icmp_unavailable()
pytestmark = pytest.mark.skipif(ICMP_SKIP is not None, reason=ICMP_SKIP or "")
ROLES = {
    "east": '[node]\nrole = "primary"\nposition = "east"\npeer_url = "https://west.test"\n',
    "west": '[node]\nrole = "peer"\nposition = "west"\nprimary_url = "https://east.test"\n',
}


class _Node:
    """What one node's API answers to the other."""

    def __init__(self, run: Run) -> None:
        """Serve a running collector's databases.

        Args:
            run: The collector.

        Returns:
            None

        Raises:
            None
        """
        parts = run.service.parts
        source, self.feed = observation_source(parts.paths, parts.uow_factory)
        self._metadata, self._observations = FakePrimary(parts.uow_factory), FakePartner(source)
        self._operations = OperationService(parts.uow_factory, run.service.clock)
        self._me = parts.collector.id

    def get_json(self, path: str, query: Mapping[str, Any] | None = None) -> Any:
        """Answer one call.

        Args:
            path: The path.
            query: Its parameters.

        Returns:
            Any: The parsed answer.

        Raises:
            KeyError: For a path that no node serves.
        """
        if path == "operations" and query is not None:
            ids = [OperationId(UUID(i)) for i in query["id"]]
            return self._told(self._operations.get_many(ids).values())
        of = self._metadata if path.startswith("metadata") else self._observations
        return of.get_json(path, query)

    def post_json(self, _path: str, body: Mapping[str, Any]) -> Any:
        """Queue an operation for this node's collector, as its route does.

        Args:
            _path: ``operations``.
            body: The kind and the devices.

        Returns:
            Any: The parsed answer.

        Raises:
            None
        """
        done = self._operations.request_many(
            [DeviceId(UUID(d)) for d in body["devices"]], actor=body["requested_by"],
            kind=OperationKind(body["kind"]), target_id=self._me)  # fmt: skip
        return self._told([op for op, _name in done.queued])

    @staticmethod
    def _told(ops: Iterable[Operation]) -> Any:
        """Describe operations as the API does.

        Args:
            ops: The operations.

        Returns:
            Any: The parsed answer.

        Raises:
            None
        """
        told = {"operations": [OperationOut.of(op, None) for op in ops], "refused": []}
        return json.loads(json.dumps(to_jsonable(told)))


async def _nodes(
    tmp_path: Path, sim: Lab, monkeypatch: pytest.MonkeyPatch
) -> tuple[Run, Run, list[_Node]]:
    """Start both collectors, each pulling the other every 0.2 s.

    Args:
        tmp_path: Test directory.
        sim: The simulator.
        monkeypatch: Replaces the HTTPS client, its token and the intervals.

    Returns:
        tuple[Run, Run, list[_Node]]: East, West, and what they serve.

    Raises:
        None
    """
    served: dict[str, _Node] = {}

    def client(
        url: str, _token: object, _settings: object, _timeout_s: float, _caller: Any = None
    ) -> Any:
        """Stand in for ``PartnerClient``.

        Args:
            url: The partner.
            _token: Unused.
            _settings: Unused.
            _timeout_s: Unused.
            _caller: Unused.

        Returns:
            Any: The partner's answers.

        Raises:
            OSError: While the partner has not started.
        """
        if url not in served:
            raise OSError("not up yet")
        node: Any = served[url]
        node.base_url = url
        return node

    monkeypatch.setattr(node_support, "PartnerClient", client)
    monkeypatch.setattr(node_support, "read_token", lambda _path: Secret("vkr_test"))
    for loop in (observation_loop, replication_loop):
        monkeypatch.setattr(loop, "PULL_INTERVAL_S", 0.2)
    runs = []
    for name, role in ROLES.items():
        paths = make_root(tmp_path / name, sim.port, role)
        config = paths.config_dir / "config.toml"
        config.write_text(config.read_text().replace("e2e-east", name))
        runs.append(await start(paths, sim))
        served[f"https://{name}.test"] = _Node(runs[-1])
    return runs[0], runs[1], list(served.values())


def _ports(run: Run, device_id: DeviceId) -> dict[InterfaceId, Interface]:
    """Return a node's interfaces of a device.

    Args:
        run: The node's collector.
        device_id: The device.

    Returns:
        dict[InterfaceId, Interface]: The interfaces by ID.

    Raises:
        None
    """
    with run.service.parts.uow_factory() as uow:
        return {i.id: i for i in device_interfaces(uow, device_id)}


async def _discover_now(run: Run, device_id: DeviceId) -> Operation:
    """Ask a node's collector to discover a device now, as a person does, and wait for the end.

    Args:
        run: The node's collector.
        device_id: The device.

    Returns:
        Operation: The operation as it ended.

    Raises:
        AssertionError: If it has not ended in 30 s.
    """
    people = OperationService(run.service.parts.uow_factory, run.service.clock)
    asked = people.request_rediscovery(device_id, actor="olivia").operation

    async def ended() -> bool:
        """Tell whether the operation has ended.

        Args:
            None

        Returns:
            bool: True once it has.

        Raises:
            None
        """
        return not people.get_many([asked.id])[asked.id].active

    assert await wait_until(ended, 30)
    return people.get_many([asked.id])[asked.id]


def test_mpos010_a_device_that_only_west_reads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """MPOS-009, MPOS-010, E.84 #6: from the choice to West's traffic and port states, and back.

    Args:
        tmp_path: Test directory.
        monkeypatch: Joins the two nodes.

    Returns:
        None

    Raises:
        None
    """

    async def scenario() -> None:
        """Turn East off for a new device, wait for West's traffic, then swap the two.

        Args:
            None

        Returns:
            None

        Raises:
            AssertionError: If an expectation fails.
        """
        spec = router(1)
        async with lab([spec]) as sim:
            east, west, served = await _nodes(tmp_path, sim, monkeypatch)
            own, other = (r.service.parts.collector.id for r in (east, west))
            stored = east.service.parts.telemetry
            off = chosen((), own, CollectorMode.OFF, lab_device(spec.name, 7).created_at)
            device = lab_device(spec.name, 7, collector_choices=off)
            with east.service.parts.uow_factory() as uow:
                uow.devices.add(device)
                uow.commit()

            async def rated(collector: Any) -> bool:
                """Tell whether East holds a collector's traffic of an interface that East named.

                Args:
                    collector: The collector.

                Returns:
                    bool: True once an interface has a rate.

                Raises:
                    None
                """
                return any(
                    o.in_bps is not None
                    for i in _ports(east, device.id)
                    for o in samples(stored, collector, i)
                )

            async def fell() -> bool:
                """Tell whether East has the port as down that fell after the walk.

                Args:
                    None

                Returns:
                    bool: True once its lifecycle is ``inactive``.

                Raises:
                    None
                """
                return _ports(east, device.id)[port].lifecycle is InterfaceLifecycle.INACTIVE

            async def forgotten() -> bool:
                """Tell whether West dropped the walk that East needs no more.

                Args:
                    None

                Returns:
                    bool: True when no file is left.

                Raises:
                    None
                """
                return list(walks.iterdir()) == []

            walks = west.service.parts.paths.state_dir / FOLDER
            assert await wait_until(lambda: rated(other), 30)
            named = _ports(east, device.id)
            assert named == _ports(west, device.id)  # one identity on both nodes
            assert InterfaceLifecycle.ACTIVE in {i.lifecycle for i in named.values()}
            assert polls(stored, own, device.id) == []  # East sent nothing
            assert len(list(walks.iterdir())) == 1
            now = await _discover_now(east, device.id)  # West walks it, and East takes that
            assert now.result is not None, now.error
            assert (now.result.interfaces, now.result.new) == (len(named), 0)
            assert polls(stored, own, device.id) == []
            assert await observation_loop.take_walk(west.service, device.id) is None
            port = next(i.id for i in named.values() if i.if_index == 2)
            assert named[port].lifecycle is InterfaceLifecycle.ACTIVE
            sim.devices[spec.name].set(Record((*IF_COLUMNS["ifOperStatus"], 2), "2", "2"))
            assert await wait_until(fell, 30)  # no walk says so: West's polls do
            with east.service.parts.uow_factory() as uow:
                held = uow.devices.get(device.id)
                assert held is not None
                swapped = chosen((), other, CollectorMode.OFF, held.updated_at)
                uow.devices.update(replace(held, collector_choices=swapped),
                                   writer=held.managed_by)  # fmt: skip
                uow.commit()
            assert await wait_until(lambda: rated(own), 30)
            assert _ports(east, device.id).keys() == named.keys()  # the same interfaces
            assert await wait_until(forgotten, 10)
            assert [await east.stop(), await west.stop()] == [0, 0]
            for node in served:
                node.feed.close()

    asyncio.run(scenario())
