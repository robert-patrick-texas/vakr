"""Discover now, for a device that only the other collector reads (MPOS-010, E.85).

Such a device has no discovery here, so its operation goes to the other node.
That node walks the device, and keeps the walk. This node then takes the walk
at once and applies it by its own rules of identity (ADR-024), instead of at
the next pull (``observation_loop.take_walk``).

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
from enum import Enum, auto
from http import HTTPStatus

from vakr.app.collector.background import Background
from vakr.app.collector.partner_work import PartnerWork
from vakr.domain.collector_choice import CollectorMode
from vakr.domain.ids import CollectorId, DeviceId
from vakr.domain.operations import Operation, OperationResult, clip
from vakr.inventory.reads import expected_collectors
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.query.reads_from import in_order, reads_from
from vakr.replication.client import PartnerError
from vakr.replication.partner_operations import PartnerReply

type Record = Callable[[Operation, OperationResult | None, str], Awaitable[None]]
"""Records how an operation ended: its counts, or the reason."""
type TakeWalk = Callable[[DeviceId], Awaitable[OperationResult | None]]
"""Takes the other node's walk of a device; ``None`` when it says nothing of the device."""
_NOT_TAKEN = "the other node walked the device, but this node could not take the walk"
TOO_EARLY = ("the other node does not know yet that it discovers this device; it hears of it "
             "within a minute, and its discovery then comes by itself")  # fmt: skip
"""It copies a choice up to 60 s late, and keeps no walk before that (E.84 #3)."""


class Walker(Enum):
    """Who walks a device that a person asks to discover now."""

    HERE = auto()
    """This collector, which is On for it."""
    THERE = auto()
    """The other node, because this collector is not On for it and the other one is."""
    NOBODY = auto()
    """Nobody: no collector is On for it, or this node has no address of the other one."""


class WalkElsewhere:
    """Hands rediscoveries to the other node and waits for them."""

    def __init__(
        self, uow_factory: MetadataUnitOfWorkFactory, own: CollectorId, partner: PartnerWork,
        take_walk: TakeWalk,
    ) -> None:  # fmt: skip
        """Bind to the other node.

        Args:
            uow_factory: Opens metadata units of work.
            own: This collector.
            partner: Asks the other node.
            take_walk: Takes the walk that the other node just made of a device, and gives the
                counts of what it changed here.

        Returns:
            None

        Raises:
            None
        """
        self._factory, self._own, self._partner = uow_factory, own, partner
        self._take_walk = take_walk
        self._waits = Background()

    def walker(self, op: Operation) -> Walker:
        """Say who shall walk a device (blocking).

        The record decides, and not the plan: for up to one pass after a person turned this
        collector off, its plan still has the device. What the other node asks for stays here.

        Args:
            op: The queued rediscovery.

        Returns:
            Walker: Who does.

        Raises:
            StorageError: If the metadata store fails.
        """
        with self._factory() as uow:
            device = uow.devices.get(op.device_id)
            if device is None:
                return Walker.NOBODY
            living = in_order(expected_collectors(uow))
            own = self._own if any(c.id == self._own for c in living) else None
            if own is not None and device.mode_at(own) is CollectorMode.ON:
                return Walker.HERE
            if op.target_id is not None or not self._partner.configured:
                return Walker.NOBODY
            reads = reads_from(device, living, own)
            return Walker.NOBODY if reads is None else Walker.THERE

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
        if result is not None:
            try:
                result = await self._take_walk(op.device_id)
            except Exception as exc:  # noqa: BLE001 - the operation ends with the reason
                early = isinstance(exc, PartnerError) and exc.status == HTTPStatus.NOT_FOUND
                result = None
                error = TOO_EARLY if early else f"{_NOT_TAKEN} ({type(exc).__name__})"
        await record(op, result, error)
