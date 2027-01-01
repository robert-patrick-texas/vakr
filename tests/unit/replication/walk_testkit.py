"""Two nodes for the tests of a walk by the peer (MPOS-010, Appendix E.84).

East is the primary and West its peer. Each has a metadata store of its own
with the same device, which a person set to Off or Ping only for East.
``WalkPartner`` answers the primary's calls as West's API does, through a JSON
round trip.

Dependencies:
    tests.contract.contract_samples, tests.unit.discovery.objset_session.

Example:
    $ uv run pytest tests/unit/replication/test_handover.py
"""

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from tests.contract import contract_samples as s
from tests.simulators.snmp.hardware_dataset import hardware_records
from tests.unit.discovery.objset_session import RecordSession
from tests.unit.replication.obs_testkit import FakePartner
from vakr.adapters.memory import MemoryTelemetry, MemoryTelemetryStore, memory_uow_factory
from vakr.app.collector.discovery_sets import read_sets
from vakr.app.collector.handover import Handover
from vakr.app.collector.peer_inventory import PeerInventory
from vakr.discovery.model import (
    DiscoveredInterface,
    DiscoveryResult,
    SubtableResult,
    SubtableStatus,
    SystemFacts,
)
from vakr.domain.collector_choice import CollectorMode, chosen
from vakr.domain.enums import IfAdminStatus, IfOperStatus
from vakr.domain.ids import BatchId, DeviceId, new_id
from vakr.domain.interfaces import Interface
from vakr.domain.inventory import Device
from vakr.domain.observations import Observation
from vakr.domain.set_values import StoredSet
from vakr.inventory.reads import device_interfaces
from vakr.inventory.service_sets import SetReadingService
from vakr.policy.rules import Policy
from vakr.ports.clock import ManualClock
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.ports.snmp import SnmpStats
from vakr.replication.client import PartnerError
from vakr.replication.serving import ObservationSource
from vakr.replication.walk_store import WalkStore

NOW = datetime(2026, 12, 31, 12, tzinfo=UTC)
SYSTEM = SystemFacts("Cisco IOS XE", "1.3.6.1.4.1.9.1.2694", 1, "", "edge1.example.net", "Lab")
UP, DOWN = IfOperStatus.UP, IfOperStatus.DOWN


def discovery(at: datetime, ports: Mapping[str, IfOperStatus]) -> DiscoveryResult:
    """Build a complete discovery with some ports.

    Args:
        at: When it began.
        ports: Each port's name and oper status.

    Returns:
        DiscoveryResult: The result of an agent that answered.

    Raises:
        None
    """
    tables = ("system", "ifTable", "ifXTable", "ipAddressTable")
    return DiscoveryResult(
        "192.0.2.1:161", at, at + timedelta(seconds=9), 9.25, SYSTEM,
        tuple(
            DiscoveredInterface(
                n, name, name, f"to-{name}", 6, 1500, 10**9, 1000, f"00:00:5e:00:53:{n:02x}",
                IfAdminStatus.UP, oper, 5, (f"198.51.100.{n}/31",), True, True, False,
            )
            for n, (name, oper) in enumerate(ports.items(), start=1)
        ),
        tuple(SubtableResult(name, SubtableStatus.COMPLETE, 5) for name in tables),
        SnmpStats(requests=9, responses=9, timeouts=0, retries=0),
    )  # fmt: skip


class WalkPartner(FakePartner):
    """West's API as the primary's pull sees it, which can spoil a walk.

    Attributes:
        asked: The paths of the walks asked for.
        spoil: Changes the answer of a walk before it is sent, if set.
    """

    base_url = "https://west.test"

    def __init__(self, source: ObservationSource) -> None:
        """Serve a node's walks.

        Args:
            source: The node's source.

        Returns:
            None

        Raises:
            None
        """
        super().__init__(source)
        self.asked: list[str] = []
        self.spoil: Any = None

    def get_json(self, path: str, query: Mapping[str, Any] | None = None) -> Any:
        """Answer as West does, and spoil a walk if asked to.

        Args:
            path: The path.
            query: Its parameters.

        Returns:
            Any: The parsed answer.

        Raises:
            PartnerError: When ``spoil`` raises it.
        """
        doc = super().get_json(path, query)
        if path.startswith("walks/"):
            self.asked.append(path)
            if self.spoil is not None:
                self.spoil(doc)
        return doc


def unreachable(_doc: object) -> None:
    """Fail as a partner whose API is busy.

    Args:
        _doc: The answer that is not sent.

    Returns:
        None

    Raises:
        PartnerError: Always.
    """
    raise PartnerError(503, "busy", "try later")


class TwoNodes:
    """East, the primary, and West, its peer, with one device that East does not read."""

    def __init__(self, state_dir: Path, mode: CollectorMode = CollectorMode.OFF) -> None:
        """Store the device on both nodes, with the choice for East.

        Args:
            state_dir: West's state directory.
            mode: What East asks of the device.

        Returns:
            None

        Raises:
            None
        """
        self.clock = ManualClock(NOW)
        self.east, self.west = s.collector("east"), s.collector("west")
        choices = chosen((), self.east.id, mode, NOW)
        self.device = s.device("edge1", credential_ref="lab", collector_choices=choices)
        self.at_east, self.at_west = memory_uow_factory(), memory_uow_factory()
        for factory in (self.at_east, self.at_west):
            with factory() as uow:
                for node in (self.east, self.west):
                    uow.collectors.add(node)
                uow.devices.add(self.device)
                uow.commit()
        self.primary = SetReadingService(self.at_east, self.east.id, Policy(), self.clock)
        self.store = WalkStore(state_dir)
        self.peer = self.start_peer()
        self.telemetry = MemoryTelemetry(MemoryTelemetryStore())
        self.handover = Handover(self.primary, self.at_east, self.telemetry.changes,
                                 self.east.id, self.clock, self.unread)  # fmt: skip
        source = ObservationSource(lambda: (self.west.id,), lambda: None, self.at_west, self.store)
        self.partner = WalkPartner(source)

    def unread(self) -> frozenset[DeviceId]:
        """Return the devices that East does not read, as its re-plan works them out.

        Args:
            None

        Returns:
            frozenset[DeviceId]: The devices.

        Raises:
            None
        """
        return frozenset(d.id for d in self.primary.devices()
                         if d.mode_at(self.east.id) is not CollectorMode.ON)  # fmt: skip

    def another(self, name: str, **fields: Any) -> Device:
        """Store one more device on both nodes, with the choice of the first one.

        Args:
            name: Its name.
            **fields: Values that differ.

        Returns:
            Device: The device.

        Raises:
            None
        """
        found = replace(self.device, id=new_id(DeviceId), name=name, **fields)
        for factory in (self.at_east, self.at_west):
            with factory() as uow:
                uow.devices.add(found)
                uow.commit()
        return found

    def start_peer(self) -> PeerInventory:
        """Return the inventory of West's collector as a start builds it.

        Args:
            None

        Returns:
            PeerInventory: The inventory.

        Raises:
            None
        """
        inner = SetReadingService(self.at_west, self.west.id, Policy(), self.clock)
        return PeerInventory(inner, self.west.id, self.store)

    def change(self, factory: MetadataUnitOfWorkFactory, **fields: Any) -> None:
        """Change the device on one node.

        Args:
            factory: The node's metadata.
            **fields: New values.

        Returns:
            None

        Raises:
            None
        """
        with factory() as uow:
            held = uow.devices.get(self.device.id)
            assert held is not None
            uow.devices.update(replace(held, **fields), writer=held.managed_by)
            uow.commit()

    def walk(self, device: Device | None = None, **ports: IfOperStatus) -> DiscoveryResult:
        """Let West's collector discover a device now, hardware and all.

        Args:
            device: The device; the first one by default.
            **ports: Each port's name and oper status.

        Returns:
            DiscoveryResult: What it found.

        Raises:
            None
        """
        device, found = device or self.device, discovery(self.clock.now_utc(), ports)
        self.peer.devices()  # as the re-plan does before a discovery
        if self.peer.reads_sets(device.id):
            session = RecordSession(hardware_records("stack3"))
            asyncio.run(read_sets(self.peer, session, self.clock, timedelta(days=7), device,
                                  found))  # fmt: skip
        self.peer.record_discovery(device.id, found, self.clock.now_utc())
        return found

    def pull(self, pages: Sequence[Sequence[Observation]] = ()) -> None:
        """Do what one pull of East does with West's walks and observations.

        Args:
            pages: Pages of West's observations, which the pull stores first.

        Returns:
            None

        Raises:
            None
        """
        self.handover.walks(self.partner, self.partner.get_json("observations/state"))
        for page in pages:
            self.telemetry.writer.write_batch(new_id(BatchId), page)
            self.handover.follow(page)
        self.handover.flush()

    def ports(self, device: Device | None = None) -> dict[str, Interface]:
        """Return East's interfaces of a device by name.

        Args:
            device: The device; the first one by default.

        Returns:
            dict[str, Interface]: The interfaces.

        Raises:
            None
        """
        with self.at_east() as uow:
            return {i.if_name or "": i for i in device_interfaces(uow, (device or self.device).id)}

    def sets(self) -> Mapping[str, StoredSet]:
        """Return East's stored object sets of the device.

        Args:
            None

        Returns:
            Mapping[str, StoredSet]: The sets by name.

        Raises:
            None
        """
        with self.at_east() as uow:
            return uow.inventory_values.sets([self.device.id]).get(self.device.id, {})
