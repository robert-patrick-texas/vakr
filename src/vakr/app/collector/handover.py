"""What the primary takes from its peer for the devices that it does not read (MPOS-010, E.84).

A person may set the primary's collector to Ping only or Off for a device. The
peer then discovers it and keeps the walk (``vakr.replication.walks``). Two
things cross in the observation pull, every 30 s:

- **The walks.** The partner's state lists them. ``Handover`` takes each that
  is newer than what this node holds, and applies it by this node's own rules,
  as it does its own discoveries: the identity of an interface stays with the
  primary (ADR-024, E.13 decision 4). The same walk twice changes nothing.
- **Up and down of the ports.** The peer's status records come with its
  observations. They are evidence for the lifecycle of a port (E.6), which would
  otherwise stand still until the next daily walk.

A walk says how the ports were when it was made. So after each walk the newest
status record of each port since then is applied once more.

Dependencies:
    vakr.replication: The walks and the partner client.
    vakr.app.collector.port_follower: The status of the ports.
    vakr.inventory: The writes of a discovery and of object sets.

Safety:
    It takes a walk only of a device that this node does not read itself, and
    only one that was made at the device's address of today. Trouble here is logged as
    node health and never ends the pull. One instance serves one thread at a time.

Example:
    >>> WALKS_PER_PASS
    50
"""

import logging
from datetime import datetime
from typing import Any, Protocol

from vakr.app.collector.discovery_attempt import ReportingInventory
from vakr.app.collector.discovery_sets import SetReadingInventory
from vakr.app.collector.port_follower import PortFollower, PortInventory, unread_here
from vakr.domain.errors import (
    ConflictError,
    DuplicateError,
    NotFoundError,
    StorageError,
    ValidationError,
)
from vakr.domain.ids import CollectorId, DeviceId
from vakr.domain.object_sets import SYSTEM_SET
from vakr.domain.operations import OperationResult
from vakr.inventory.source.seen import stored_sets
from vakr.operations import result_of
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.ports.telemetry.acceptance import AcceptanceQuery
from vakr.replication.client import EgressError, PartnerError, PartnerReader
from vakr.replication.walks import listed_walks, walk_from_json

_LOG = logging.getLogger(__name__)
WALKS_PER_PASS = 50
"""Walks that one pull takes at most, so the observations never wait long behind them (E.84)."""


class HandoverInventory(SetReadingInventory, ReportingInventory, PortInventory, Protocol):
    """The primary's inventory: it stores a discovery, its sets, and the status of ports."""


class Handover(PortFollower):
    """Applies the peer's walks and port status for the devices that this node does not read."""

    def __init__(
        self, inventory: HandoverInventory, uow_factory: MetadataUnitOfWorkFactory,
        marks: AcceptanceQuery, own: CollectorId, clock: Clock,
    ) -> None:  # fmt: skip
        """Bind to the primary's stores.

        Args:
            inventory: The primary's inventory service.
            uow_factory: Opens metadata units of work.
            marks: The stored status records.
            own: This node's collector.
            clock: UTC time for what is stored.

        Returns:
            None

        Raises:
            None
        """
        super().__init__(inventory, uow_factory, marks, own, clock)
        self._discoveries = inventory
        self._refused: dict[DeviceId, datetime] = {}

    def walks(self, client: PartnerReader, state: Any) -> None:
        """Take the partner's walks that are newer than what this node holds.

        Args:
            client: The partner.
            state: Its parsed ``observations/state`` answer.

        Returns:
            None

        Raises:
            None
        """
        try:
            listed = listed_walks(state)
            wanted = self._wanted(listed) if listed else []
        except (ValidationError, StorageError) as exc:
            _LOG.warning("cannot tell which discoveries of the other node are new: %s", exc,
                         extra={"event_id": "replication.walks_unavailable"})  # fmt: skip
            return
        for device_id in wanted[:WALKS_PER_PASS]:
            try:
                if self.take(client, device_id) is None:
                    self._refused[device_id] = listed[device_id]
            except ValidationError as exc:  # asked for again only when the partner has a newer one
                self._refused[device_id] = listed[device_id]
                self._failed(device_id, exc)
            except (
                PartnerError,
                NotFoundError,
                ConflictError,
                DuplicateError,
                StorageError,
            ) as exc:
                self._failed(device_id, exc)  # the next pull tries again
            except EgressError as exc:
                self._failed(device_id, exc)
                return  # the partner is out of reach: so are its other walks

    def take(self, client: PartnerReader, device_id: DeviceId) -> OperationResult | None:
        """Take one walk from the partner and apply it, as this node's own discovery.

        The discovery is stored before the sets. Their read of the set ``system`` is what says that
        a walk was taken, so a walk that failed half-way is taken again.

        Args:
            client: The partner.
            device_id: The device.

        Returns:
            OperationResult | None: The counts of what it changed. ``None`` when the walk was made
            at another address or hirdir key than the device has now: it says nothing of the
            device (E.46 #39).

        Raises:
            ValidationError: If the walk is malformed, or this node reads the device itself.
            NotFoundError: If inventory no longer knows the device.
            ConflictError, DuplicateError, StorageError: If it cannot be stored.
            PartnerError, EgressError: If the partner does not give it.
        """
        walk = walk_from_json(client.get_json(f"walks/{device_id}"))
        with self._uow() as uow:
            device = uow.devices.get(device_id)
        if device is None:
            raise NotFoundError("device", device_id)
        if walk.device_id != device_id or not unread_here(self._uow, self._own, [device_id]):
            raise ValidationError("the walk is not of a device that the other node reads alone")
        if walk.system.polled_as != device.polled_as:
            return None
        report = self._discoveries.record_discovery_report(device_id, walk.found,
                                                         self._clock.now_utc())  # fmt: skip
        self._discoveries.record_sets(device_id, walk.reads, walk.drop)
        self._discoveries.poll_plan(device_id)  # the rules' tiers, now that the hardware is known
        self.since(walk)
        _LOG.info("took the discovery of %s from the other node", device.name,
                  extra={"event_id": "replication.walk_taken"})  # fmt: skip
        return result_of(walk.found, report.changes, report.capability_changes)

    def _wanted(self, listed: dict[DeviceId, datetime]) -> list[DeviceId]:
        """Return the devices whose listed walk is new here, oldest walk first.

        Args:
            listed: When the partner's walk of each device began.

        Returns:
            list[DeviceId]: Devices that this node does not read itself.

        Raises:
            StorageError: If metadata cannot be read.
        """
        with self._uow() as uow:
            stored = stored_sets(uow, list(listed), (SYSTEM_SET,))
        held = {device_id: sets[SYSTEM_SET].read.read_at for device_id, sets in stored.items()}
        new = [d for d, at in listed.items()
               if self._refused.get(d) != at and (d not in held or held[d] < at)]  # fmt: skip
        unread = unread_here(self._uow, self._own, new)
        return sorted((d for d in new if d in unread), key=listed.__getitem__)

    def _failed(self, device_id: DeviceId, exc: Exception) -> None:
        """Log a walk that could not be taken, as trouble of the node.

        Args:
            device_id: The device.
            exc: Why.

        Returns:
            None

        Raises:
            None
        """
        _LOG.warning("cannot take the discovery of device %s from the other node: %s", device_id,
                     exc, extra={"event_id": "replication.walk_failed"})  # fmt: skip
