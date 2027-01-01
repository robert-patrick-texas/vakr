"""Discover now, for a device that only the other collector reads (MPOS-010, E.85).

Such a device has no discovery here, so its operation goes to the other node.
That node walks the device, and keeps the walk. This node then takes the walk
at once and applies it by its own rules of identity (ADR-024), instead of at
the next pull. ``take_walk`` does that part.

Dependencies:
    vakr.app.collector.partner_work: The talk with the other node, which ``CheckRunner`` stops.
    vakr.query.reads_from: Which collector reads a device (E.83 #4).

Safety:
    Only an operation without a target goes to the other node, so a request
    never goes back and forth. The other node accepts one on a peer alone.

Example:
    >>> WalkElsewhere.__name__
    'WalkElsewhere'
"""

import asyncio
from collections.abc import Awaitable, Callable, Sequence

from vakr.app.collector.background import Background
from vakr.app.collector.partner_work import PartnerWork
from vakr.domain.ids import CollectorId, DeviceId
from vakr.domain.operations import Operation, OperationResult, clip
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.query.catalog_index import read_collectors
from vakr.query.reads_from import reads_from
from vakr.replication.partner_operations import PartnerReply

type Record = Callable[[Operation, OperationResult | None, str], Awaitable[None]]
"""Records how an operation ended: its counts, or the reason."""
_NOT_TAKEN = "the other node walked the device, but this node could not take the walk"


class WalkElsewhere:
    """Hands rediscoveries to the other node and waits for them.

    Attributes:
        take_walk: Takes the walk that the other node just made of a device, and gives the
            counts of what it changed here; ``None`` keeps the counts of the other node.
    """

    take_walk: Callable[[DeviceId], Awaitable[OperationResult | None]] | None = None

    def __init__(
        self, uow_factory: MetadataUnitOfWorkFactory, own: CollectorId, partner: PartnerWork
    ) -> None:
        """Bind to the other node.

        Args:
            uow_factory: Opens metadata units of work.
            own: This collector.
            partner: Asks the other node.

        Returns:
            None

        Raises:
            None
        """
        self._factory, self._own, self._partner = uow_factory, own, partner
        self._waits = Background()

    def takes(self, op: Operation) -> bool:
        """Tell whether the other node shall walk a device, and not this collector (blocking).

        The record decides, and not the plan: for up to one pass after a person turned this
        collector off, its plan still has the device.

        Args:
            op: The queued rediscovery.

        Returns:
            bool: True for a device that only another collector reads, by a person's choice.

        Raises:
            StorageError: If the metadata store fails.
        """
        if op.target_id is not None or not self._partner.configured:
            return False
        with self._factory() as uow:
            device = uow.devices.get(op.device_id)
            if device is None or not device.collector_choices:
                return False
            return reads_from(device, read_collectors(uow), self._own) not in (None, self._own)

    def send(self, ops: Sequence[Operation], record: Record) -> None:
        """Hand claimed rediscoveries over, and record each one when its reply is there.

        Args:
            ops: The claimed rediscoveries.
            record: Records how each one ended.

        Returns:
            None

        Raises:
            None
        """
        replies = self._partner.ask(ops)
        for op in ops:
            self._waits.start(self._finish(op, replies[op.id], record))

    async def stop(self) -> None:
        """Stop waiting; the operations stay ``running`` for restart recovery.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        await self._waits.stop()

    async def _finish(
        self, op: Operation, reply: asyncio.Future[PartnerReply], record: Record
    ) -> None:
        """Wait for the other node's walk, take it, and record the outcome.

        Args:
            op: The running operation.
            reply: The other node's reply to come.
            record: Records how it ended.

        Returns:
            None

        Raises:
            None
        """
        there = await reply
        result, error = there.result, there.error or _NOT_TAKEN
        if there.said:  # its words are of its own collector, and this operation is of this one
            error = clip(f"the other node says: {error}")
        if result is not None and self.take_walk is not None:
            try:
                result = await self.take_walk(op.device_id)
            except Exception as exc:  # noqa: BLE001 - the operation ends with the reason
                result, error = None, f"{_NOT_TAKEN} ({type(exc).__name__})"
        await record(op, result, error)
