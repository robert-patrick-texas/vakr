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
status record of each port since then is applied once more, and one from before
it never is.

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
from collections.abc import Callable, Collection
from datetime import datetime
from typing import Any, Protocol

from vakr.app.collector.discovery_attempt import ReportingInventory
from vakr.app.collector.discovery_sets import SetReadingInventory
from vakr.app.collector.port_follower import (
    MAX_AHEAD,
    PortFollower,
    PortInventory,
    walked_at,
)
from vakr.domain.collector_choice import CollectorMode
from vakr.domain.errors import (
    ConflictError,
    DuplicateError,
    NotFoundError,
    StorageError,
    ValidationError,
)
from vakr.domain.ids import CollectorId, DeviceId
from vakr.domain.operations import OperationResult
from vakr.lifecycle.egress.errors import ResponseTooLargeError
from vakr.operations import result_of
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.ports.telemetry.changes import ChangeQuery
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
        changes: ChangeQuery, own: CollectorId, clock: Clock,
        unread: Callable[[], Collection[DeviceId]],
    ) -> None:  # fmt: skip
        """Bind to the primary's stores.

        Args:
            inventory: The primary's inventory service.
            uow_factory: Opens metadata units of work.
            changes: The stored status records.
            own: This node's collector.
            clock: UTC time for what is stored.
            unread: Returns the devices that this node does not read, by a person's choice, as
                the last re-plan saw them.

        Returns:
            None

        Raises:
            None
        """
        super().__init__(inventory, uow_factory, changes, clock, unread)
        self._discoveries, self._own = inventory, own
        self._refused: dict[DeviceId, datetime] = {}
        self._silent: set[DeviceId] = set()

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
        silent = 0
        for device_id in wanted[:WALKS_PER_PASS]:
            try:
                if self.take(client, device_id) is None:
                    self._refused[device_id] = listed[device_id]
                self._silent.discard(device_id)
            except (ValidationError, ResponseTooLargeError) as exc:
                # asked for again only when the partner has a newer one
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
                self._silent.add(device_id)
                silent += 1
                if silent > 1:  # one slow walk holds up no other; two say that nobody answers
                    return

    def take(self, client: PartnerReader, device_id: DeviceId) -> OperationResult | None:
        """Take one walk from the partner and apply it, as this node's own discovery.

        The sets are stored after the discovery and after the newer status of the ports is noted.
        Their read of the set ``system`` is what says that a walk was taken, so a walk that failed
        half-way is taken again.

        Args:
            client: The partner.
            device_id: The device.

        Returns:
            OperationResult | None: The counts of what it changed. ``None`` when the walk was made
            at another address or hirdir key than the device has now: it says nothing of the
            device (E.46 #39).

        Raises:
            ValidationError: If the walk is malformed or from the future, if this node reads the
                device itself, or if it does not know the collector that walked it.
            NotFoundError: If inventory no longer knows the device.
            ConflictError, DuplicateError, StorageError: If it cannot be stored.
            PartnerError, EgressError: If the partner does not give it.
        """
        walk = walk_from_json(client.get_json(f"walks/{device_id}"))
        with self._uow() as uow:
            device, walker = uow.devices.get(device_id), uow.collectors.get(walk.collector_id)
        if device is None:
            raise NotFoundError("device", device_id)
        if walker is None:  # a third collector is refused, and its walks too (E.90 #6)
            raise ValidationError("the walk is from a collector that this node does not know")
        if walk.device_id != device_id or device.mode_at(self._own) is CollectorMode.ON:
            raise ValidationError("the walk is not of a device that the other node reads alone")
        now = self._clock.now_utc()
        if walk.system.read_at > now + MAX_AHEAD:
            raise ValidationError("the walk is from the future; correct the clock of the other "
                                  "node, then discover the device again")  # fmt: skip
        if walk.system.polled_as != device.polled_as:
            return None
        report = self._discoveries.record_discovery_report(device_id, walk.found, now)
        self.since(walk)
        self._discoveries.record_sets(device_id, walk.reads, walk.drop)
        self._discoveries.poll_plan(device_id)  # the rules' tiers, now that the hardware is known
        _LOG.info("took the discovery of %s from the other node", device.name,
                  extra={"event_id": "replication.walk_taken"})  # fmt: skip
        return result_of(walk.found, report.changes, report.capability_changes)

    def _wanted(self, listed: dict[DeviceId, datetime]) -> list[DeviceId]:
        """Return the devices whose listed walk is new here, oldest walk first.

        A device whose walk got no answer the last time comes after all others, so that two of
        them don't end each pass before the others had their turn.

        Args:
            listed: When the partner's walk of each device began.

        Returns:
            list[DeviceId]: Devices that this node does not read itself.

        Raises:
            StorageError: If metadata cannot be read.
        """
        unread = self._unread()
        new = [d for d, at in listed.items() if d in unread and self._refused.get(d) != at]
        if not new:
            return []
        with self._uow() as uow:
            held = walked_at(uow, new)
        return sorted((d for d in new if d not in held or held[d] < listed[d]),
                      key=lambda d: (d in self._silent, listed[d]))  # fmt: skip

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
