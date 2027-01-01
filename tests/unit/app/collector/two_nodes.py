"""Two nodes in one process, each with its own store and API, that ask each other (E.85).

``Pair`` holds ``east``, the primary, and ``west``, the peer. Each ``Node`` is
the real application over a memory store, with the real watcher, and reaches
the other one through its routes with a replication token, as ``PartnerClient``
does over HTTPS. Only the pings, the SNMP read and the discovery are scripted.

Dependencies:
    tests.unit.api.api_testkit; vakr.app.collector, vakr.api.

Example:
    >>> Pair.__name__
    'Pair'
"""

import asyncio
import json
from collections.abc import Mapping
from typing import Any

from tests.contract import contract_samples as s
from tests.unit.api.api_testkit import ApiKit
from vakr.api.app import create_app
from vakr.app.collector.checks import CheckRunner
from vakr.app.collector.discovery_attempt import FAILED, Attempt
from vakr.app.collector.operations import OperationWatcher
from vakr.app.collector.partner_work import PartnerWork, partner_collector
from vakr.app.collector.walk_elsewhere import WalkElsewhere
from vakr.config.node import NodeSettings
from vakr.domain.check_answers import CheckAnswer, PingAnswer, SnmpAnswer
from vakr.domain.ids import CollectorId, DeviceId, OperationId
from vakr.domain.inventory import Device
from vakr.domain.operations import Operation, OperationResult
from vakr.ports.clock import SystemClock
from vakr.query.catalog_index import read_collectors
from vakr.replication.client import PartnerError
from vakr.replication.serving import ObservationSource


class ApiPartner:
    """The other node's replication routes, called in this process.

    Attributes:
        down: What each request raises while the other node can't be reached.
        calls: Each request's method and path.
    """

    def __init__(self, kit: ApiKit, label: str) -> None:
        """Bind to a node with a token that it issued.

        Args:
            kit: The node that is asked.
            label: The token's label: the node that asks.

        Returns:
            None

        Raises:
            None
        """
        token = kit.auth.replication.create(label, actor="test").token.reveal()
        self._client = kit.client(headers={"Authorization": f"Bearer {token}"})
        self.down: Exception | None = None
        self.calls: list[str] = []

    def get_json(self, path: str, query: Mapping[str, Any] | None = None) -> Any:
        """GET, as ``PartnerClient`` does.

        Args:
            path: The route.
            query: Its parameters.

        Returns:
            Any: The parsed answer.

        Raises:
            PartnerError: For any answer but 200 and 202.
        """
        return self._answer("GET", path, params=query)

    def post_json(self, path: str, body: Mapping[str, Any]) -> Any:
        """POST, as ``PartnerClient`` does.

        Args:
            path: The route.
            body: What is asked.

        Returns:
            Any: The parsed answer.

        Raises:
            PartnerError: For any answer but 200 and 202.
        """
        return self._answer("POST", path, content=json.dumps(body),
                            headers={"Content-Type": "application/json"})  # fmt: skip

    def _answer(self, method: str, path: str, **parts: Any) -> Any:
        """Send one request.

        Args:
            method: ``GET`` or ``POST``.
            path: The route.
            **parts: The rest of the request.

        Returns:
            Any: The parsed answer.

        Raises:
            PartnerError: For any answer but 200 and 202.
        """
        self.calls.append(f"{method} {path}")
        if self.down is not None:
            raise self.down
        reply = self._client.request(method, f"/api/v1/replication/{path}", **parts)
        if reply.status_code not in (200, 202):
            found = reply.json()
            raise PartnerError(reply.status_code, found["code"], found["message"])
        return reply.json()


class ScriptedCheck:
    """This collector's own part, answered from a script.

    Attributes:
        collector_id: The collector.
        asked: The devices checked, in order.
        gate: While it is not set, every check waits.
    """

    def __init__(self, collector_id: CollectorId, rtt_us: int) -> None:
        """Answer every check with one time.

        Args:
            collector_id: The collector.
            rtt_us: The time of its ping and of its SNMP answer.

        Returns:
            None

        Raises:
            None
        """
        self.collector_id, self._rtt_us = collector_id, rtt_us
        self.asked: list[str] = []
        self.gate = asyncio.Event()
        self.gate.set()

    async def check(self, device: Device) -> CheckAnswer:
        """Answer one check.

        Args:
            device: The device.

        Returns:
            CheckAnswer: Both halves.

        Raises:
            None
        """
        self.asked.append(device.name)
        await self.gate.wait()
        return CheckAnswer(self.collector_id, s.T0, PingAnswer(1, self._rtt_us),
                           SnmpAnswer(self._rtt_us, name=device.name))  # fmt: skip


class ScriptedRunner:
    """A discovery runner that walks what it is told to, and ends at once.

    Attributes:
        mine: The devices that this collector discovers.
        slots: Free slots.
        outcome: How each walk ends.
        walked: The devices walked, in order.
        planned: Whether the first plan is loaded.
    """

    planned = True

    def __init__(self) -> None:
        """Start with no device and one free slot.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        self.mine: set[DeviceId] = set()
        self.slots = 1
        self.outcome = Attempt(FAILED, "the agent did not answer")
        self.walked: list[DeviceId] = []
        self._tasks: set[asyncio.Future[None]] = set()

    def discovers(self, device_id: DeviceId) -> bool:
        """Tell whether this collector discovers a device.

        Args:
            device_id: The device.

        Returns:
            bool: True for one of ``mine``.

        Raises:
            None
        """
        return device_id in self.mine

    def free_slots(self) -> int:
        """Return the free slots.

        Args:
            None

        Returns:
            int: ``slots``.

        Raises:
            None
        """
        return self.slots

    def run_now(self, device_id: DeviceId, hook: Any) -> bool:
        """Walk a device and report the scripted outcome.

        Args:
            device_id: The device.
            hook: Awaited with the outcome.

        Returns:
            bool: True.

        Raises:
            None
        """
        self.walked.append(device_id)
        task = asyncio.ensure_future(hook(self.outcome))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return True


class Node:
    """One node: its stores, its API, its watcher, and its way to the other one.

    Attributes:
        addressed: Whether its configuration has the address of the other node.
        taken: What it changes when it takes a walk of the other node; ``None``: it can't.
        took: The devices whose walk it took.
    """

    addressed = True
    taken: OperationResult | None = OperationResult(24)
    kit: ApiKit
    own: ScriptedCheck
    runner: ScriptedRunner
    partner: ApiPartner
    watcher: OperationWatcher

    def __init__(self, kit: ApiKit, me: CollectorId, rtt_us: int) -> None:
        """Serve the node's own collector over the replication routes.

        Args:
            kit: The application over its store.
            me: Its collector.
            rtt_us: The times that its checks give.

        Returns:
            None

        Raises:
            None
        """
        self.kit, self.me = kit, me
        kit.context.observations = ObservationSource(lambda: (me,), lambda: None, kit.fleet.uow)
        self.own, self.runner = ScriptedCheck(me, rtt_us), ScriptedRunner()
        self.took: list[DeviceId] = []

    async def take_walk(self, device_id: DeviceId) -> OperationResult | None:
        """Take the other node's walk of a device, as ``observation_loop.take_walk`` does.

        Args:
            device_id: The device.

        Returns:
            OperationResult | None: ``taken``.

        Raises:
            None
        """
        self.took.append(device_id)
        return self.taken

    def connect(self, other: Node, label: str) -> None:
        """Give this node its watcher, which asks the other node.

        Args:
            other: The other node.
            label: This node's label on its token there.

        Returns:
            None

        Raises:
            None
        """
        uow, clock = self.kit.fleet.uow, self.kit.fleet.clock
        self.partner = ApiPartner(other.kit, label)
        work = PartnerWork(lambda: self.partner, SystemClock(), lambda: self.addressed)

        def known() -> CollectorId | None:
            """Return the other node's collector as this node knows it.

            Args:
                None

            Returns:
                CollectorId | None: The collector.

            Raises:
                None
            """
            with uow() as tx:
                return partner_collector(None, read_collectors(tx), self.me)

        self.watcher = OperationWatcher(self.runner, uow, self.me, clock)  # ty: ignore[invalid-argument-type]
        self.watcher.checks = CheckRunner(uow, clock, self.own, work, known)  # ty: ignore[invalid-argument-type]
        self.watcher.elsewhere = WalkElsewhere(uow, self.me, work, self.take_walk)

    def operation(self, operation_id: OperationId) -> Operation:
        """Read one operation of this node.

        Args:
            operation_id: The operation.

        Returns:
            Operation: The record.

        Raises:
            AssertionError: If it does not exist.
        """
        with self.kit.fleet.uow() as tx:
            found = tx.operations.get(operation_id)
        assert found is not None
        return found


class Pair:
    """East, the primary, and west, the peer, with the same collectors and devices.

    Attributes:
        east, west: The nodes.
    """

    def __init__(self, *devices: Device) -> None:
        """Build both nodes.

        Args:
            *devices: The devices that both know.

        Returns:
            None

        Raises:
            None
        """
        kits = [ApiKit.create(positions=()) for _ in range(2)]
        # The kits share one app, which serves the last context: the first needs its own.
        kits[0].app = create_app(kits[0].context)
        both = [s.collector("east"), s.collector("west")]
        for kit in kits:
            for c in both:
                kit.fleet.add("collectors", c)
            for d in devices:
                kit.fleet.add("devices", d)
        kits[1].context.node = NodeSettings("peer", "west", "https://vakr-east.example.net")
        self.east = Node(kits[0], both[0].id, 900)
        self.west = Node(kits[1], both[1].id, 61_000)
        self.east.connect(self.west, "east")
        self.west.connect(self.east, "west")

    async def until_ended(self, node: Node, operation_id: OperationId, *, west: bool = True
                          ) -> Operation:  # fmt: skip
        """Let the watchers pass until an operation has ended.

        Args:
            node: The node that holds the operation.
            operation_id: The operation.
            west: Whether the watcher of west runs at all.

        Returns:
            Operation: The operation as it ended.

        Raises:
            AssertionError: If it does not end in 10 s.
        """
        for _ in range(500):
            await self.east.watcher.pass_once()
            if west:
                await self.west.watcher.pass_once()
            found = node.operation(operation_id)
            if not found.active:
                return found
            await asyncio.sleep(0.02)
        raise AssertionError(f"the operation did not end: {found}")
