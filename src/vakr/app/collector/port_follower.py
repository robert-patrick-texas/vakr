"""Up and down of the ports that only the other node reads (E.6, MPOS-010, E.84).

The primary owns the lifecycle of a port, and learns it from its own Stage 1
polls. Where a person set its collector to Ping only or Off for a device, the
status records of the partner take their place: they come with its
observations, one for each change. Without them a port that goes down would
stay ``active`` until the next daily walk.

``PortFollower`` keeps the newest record of each port until ``flush`` has
applied it, so trouble of the metadata store loses none.

Dependencies:
    vakr.inventory.stage1_lifecycle: The rules, as for this node's own polls.
    vakr.ports.telemetry.acceptance: The stored status records.

Safety:
    A device that this node reads itself is left to its own polls. Bounded by the
    ports of the other devices. One instance serves one thread at a time.

Example:
    >>> PortFollower.__name__
    'PortFollower'
"""

import logging
from collections.abc import Collection, Sequence
from datetime import timedelta
from typing import Protocol

from vakr.app.collector.status_tracker import LIFECYCLE_BATCH
from vakr.domain.collector_choice import CollectorMode
from vakr.domain.enums import IfAdminStatus, IfOperStatus
from vakr.domain.errors import ConflictError, StorageError
from vakr.domain.ids import CollectorId, DeviceId, InterfaceId
from vakr.domain.observations import InterfaceStatusObservation, Observation
from vakr.domain.series import TimeWindow
from vakr.domain.timestamps import from_epoch_us
from vakr.inventory.reads import device_interfaces
from vakr.inventory.stage1_lifecycle import StatusEvidence
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.ports.telemetry.acceptance import AcceptanceQuery
from vakr.query.interface_status import int_status
from vakr.replication.walks import Walk

_LOG = logging.getLogger(__name__)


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


def unread_here(
    uow_factory: MetadataUnitOfWorkFactory, own: CollectorId, devices: Collection[DeviceId]
) -> set[DeviceId]:
    """Return those of some devices that this node does not read by a person's choice.

    Args:
        uow_factory: Opens metadata units of work.
        own: This node's collector.
        devices: The devices.

    Returns:
        set[DeviceId]: Those that are Off or Ping only here; not one that is gone.

    Raises:
        StorageError: If metadata cannot be read.
    """
    if not devices:
        return set()
    with uow_factory() as uow:
        found = [uow.devices.get(d) for d in devices]
    return {d.id for d in found if d and d.mode_at(own) is not CollectorMode.ON}


class PortFollower:
    """Applies the partner's port status where this node does not read the device."""

    def __init__(
        self, inventory: PortInventory,
        uow_factory: MetadataUnitOfWorkFactory, marks: AcceptanceQuery, own: CollectorId,
        clock: Clock,
    ) -> None:  # fmt: skip
        """Start with nothing noted.

        Args:
            inventory: The primary's inventory, which owns the lifecycle of ports.
            uow_factory: Opens metadata units of work.
            marks: The stored status records.
            own: This node's collector.
            clock: UTC time.

        Returns:
            None

        Raises:
            None
        """
        self._inventory, self._uow, self._marks = inventory, uow_factory, marks
        self._own, self._clock = own, clock
        self._waiting: dict[InterfaceId, tuple[DeviceId, StatusEvidence]] = {}

    def follow(self, observations: Sequence[Observation]) -> None:
        """Note the newest status record of each port; ``flush`` applies them.

        Args:
            observations: One stored page of the partner's observations.

        Returns:
            None

        Raises:
            None
        """
        for o in observations:
            if isinstance(o, InterfaceStatusObservation):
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
        try:
            unread = unread_here(self._uow, self._own, {d for d, _e in self._waiting.values()})
            self._waiting = {i: w for i, w in self._waiting.items() if w[0] in unread}
            while batch := list(self._waiting.items())[:LIFECYCLE_BATCH]:
                self._inventory.record_stage1_status([evidence for _i, (_d, evidence) in batch])
                for interface_id, _w in batch:
                    del self._waiting[interface_id]
        except (ConflictError, StorageError) as exc:
            _LOG.warning("cannot record up and down of ports that the other node reads (%s); will "
                         "retry", type(exc).__name__,
                         extra={"event_id": "replication.lifecycle_unavailable"})  # fmt: skip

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
        for port in ports:
            for mark in self._marks.status_marks(port, walk.collector_id, window, limit=1,
                                                 newest_first=True).items:  # fmt: skip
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
