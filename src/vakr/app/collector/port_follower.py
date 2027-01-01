"""Up and down of the ports that only the other node reads (E.6, MPOS-010, E.84).

The primary owns the lifecycle of a port, and learns it from its own Stage 1
polls. Where a person set its collector to Ping only or Off for a device, the
status records of the partner take their place: they come with its
observations, one for each change. Without them a port that goes down would
stay ``active`` until the next daily walk.

``PortFollower`` keeps the newest record of each port until ``flush`` has
applied it, so trouble of the metadata store loses none. It applies them inside
the pull, and not through the queue of ``StatusTracker``: a stop drops that
queue, because this node's own polls say everything again at the next start. A
partner's record comes once.

Dependencies:
    vakr.inventory.stage1_lifecycle: The rules, as for this node's own polls.
    vakr.ports.telemetry.changes: The stored status records.

Safety:
    A device that this node reads itself is left to its own polls, whatever a
    record says. Bounded by the ports of the other devices. One instance serves
    one thread at a time.

Example:
    >>> PortFollower.__name__
    'PortFollower'
"""

import logging
from collections.abc import Callable, Collection, Sequence
from datetime import datetime, timedelta
from typing import Protocol

from vakr.app.collector.status_tracker import LIFECYCLE_BATCH
from vakr.domain.enums import IfAdminStatus, IfOperStatus
from vakr.domain.errors import ConflictError, StorageError
from vakr.domain.ids import DeviceId, InterfaceId
from vakr.domain.object_sets import SYSTEM_SET
from vakr.domain.observations import InterfaceStatusObservation, Observation
from vakr.domain.series import TimeWindow
from vakr.domain.timestamps import from_epoch_us
from vakr.inventory.reads import device_interfaces
from vakr.inventory.source.seen import stored_sets
from vakr.inventory.stage1_lifecycle import StatusEvidence
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWork, MetadataUnitOfWorkFactory
from vakr.ports.telemetry.changes import ChangeQuery
from vakr.query.interface_status import int_status
from vakr.replication.walks import Walk

_LOG = logging.getLogger(__name__)
MAX_AHEAD = timedelta(minutes=5)
"""How far the clocks of the two nodes may differ. A walk from further ahead would count as the
newest one until that time has come (E.84)."""


class PortInventory(Protocol):
    """An inventory that follows up and down of ports in their lifecycle (the primary's)."""

    def record_stage1_status(self, items: Sequence[StatusEvidence]) -> int:
        """Apply status changes to the lifecycle of interfaces.

        Args:
            items: At most one batch.

        Returns:
            int: Interfaces whose lifecycle changed.

        Raises:
            ConflictError, StorageError: The caller keeps the batch and tries again.
        """
        ...


def walked_at(uow: MetadataUnitOfWork, devices: Collection[DeviceId]) -> dict[DeviceId, datetime]:
    """Return when the newest stored discovery of some devices began.

    Args:
        uow: The open unit of work.
        devices: The devices.

    Returns:
        dict[DeviceId, datetime]: The time (UTC) by device; one never discovered is absent.

    Raises:
        StorageError: If metadata cannot be read.
    """
    stored = stored_sets(uow, list(devices), (SYSTEM_SET,))
    return {device_id: sets[SYSTEM_SET].read.read_at for device_id, sets in stored.items()}


class PortFollower:
    """Applies the partner's port status where this node does not read the device."""

    def __init__(
        self, inventory: PortInventory,
        uow_factory: MetadataUnitOfWorkFactory, changes: ChangeQuery, clock: Clock,
        unread: Callable[[], Collection[DeviceId]],
    ) -> None:  # fmt: skip
        """Start with nothing noted.

        Args:
            inventory: The primary's inventory, which owns the lifecycle of ports.
            uow_factory: Opens metadata units of work.
            changes: The stored status records.
            clock: UTC time.
            unread: Returns the devices that this node does not read, by a person's choice.

        Returns:
            None

        Raises:
            None
        """
        self._inventory, self._uow, self._changes = inventory, uow_factory, changes
        self._clock, self._unread = clock, unread
        self._waiting: dict[InterfaceId, tuple[DeviceId, StatusEvidence]] = {}

    def follow(self, observations: Sequence[Observation]) -> None:
        """Note the newest status of each port that this node does not read; ``flush`` applies it.

        Args:
            observations: One stored page of the partner's observations.

        Returns:
            None

        Raises:
            None
        """
        if not (unread := self._unread()):
            return
        for o in observations:
            if isinstance(o, InterfaceStatusObservation) and o.device_id in unread:
                self._note(o.device_id, StatusEvidence(o.interface_id, o.timestamp, o.admin_status,
                                                       o.oper_status))  # fmt: skip

    def flush(self) -> None:
        """Apply the noted status of the ports that this node does not read; keep what fails.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        unread = self._unread()  # a choice may have changed since a record was noted
        self._waiting = {i: w for i, w in self._waiting.items() if w[0] in unread}
        if not self._waiting:
            return
        try:
            self._waiting = self._in_force()
            while batch := list(self._waiting.items())[:LIFECYCLE_BATCH]:
                self._inventory.record_stage1_status([evidence for _i, (_d, evidence) in batch])
                for interface_id, _w in batch:
                    del self._waiting[interface_id]
        except (ConflictError, StorageError) as exc:
            _LOG.warning("cannot record up and down of ports that the other node reads (%s); will "
                         "retry", type(exc).__name__,
                         extra={"event_id": "replication.lifecycle_unavailable"})  # fmt: skip

    def _in_force(self) -> dict[InterfaceId, tuple[DeviceId, StatusEvidence]]:
        """Return the noted status without what says nothing of a port as it is now.

        A record from before the newest walk is older than the walk, which said how each port was.
        The pull of a long backlog brings many. The walk may be this node's own, and the record has
        the partner's clock, so one that is a little older counts too. A record that names another
        device's port is the partner's mistake.

        Args:
            None

        Returns:
            dict[InterfaceId, tuple[DeviceId, StatusEvidence]]: The rest.

        Raises:
            StorageError: If metadata cannot be read.
        """
        devices = {device_id for device_id, _e in self._waiting.values()}
        with self._uow() as uow:
            walked = walked_at(uow, devices)
            owner = {i.id: d for d in devices for i in device_interfaces(uow, d)}
        since = {d: at - MAX_AHEAD for d, at in walked.items()}
        return {i: (d, e) for i, (d, e) in self._waiting.items()
                if owner.get(i) == d and (d not in since or since[d] <= e.at)}  # fmt: skip

    def since(self, walk: Walk) -> None:
        """Note the newest stored status of each port since a walk began: it is newer than the walk.

        Args:
            walk: The walk just applied.

        Returns:
            None

        Raises:
            StorageError: If a store cannot be read.
        """
        start = walk.found.started_at
        window = TimeWindow(start, max(start, self._clock.now_utc()) + timedelta(minutes=1))
        with self._uow() as uow:
            ports = [i.id for i in device_interfaces(uow, walk.device_id) if i.if_index is not None]
        logs = self._changes.status_log(walk.collector_id, ports, window)
        for port, log in logs.items():
            for mark in log.marks[-1:]:
                self._note(walk.device_id, StatusEvidence(
                    port, from_epoch_us(mark.ts_us), int_status(IfAdminStatus, mark.admin_status),
                    int_status(IfOperStatus, mark.oper_status)))  # fmt: skip

    def _note(self, device_id: DeviceId, evidence: StatusEvidence) -> None:
        """Keep a port's status unless a newer one waits already.

        Args:
            device_id: The port's device.
            evidence: Its status.

        Returns:
            None

        Raises:
            None
        """
        held = self._waiting.get(evidence.interface_id)
        if held is None or held[1].at <= evidence.at:
            self._waiting[evidence.interface_id] = (device_id, evidence)
