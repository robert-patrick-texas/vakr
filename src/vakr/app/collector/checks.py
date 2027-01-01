"""Running the checks that people ask for: this collector's part, and the other one's (E.85).

``CheckRunner.start`` claims every queued check at once and answers each in the
background, so a check never waits for a walk. What bounds the work is
``OwnCheck`` (devices at once) and ``PartnerWork`` (one conversation for each
request), and not the claim: a check that waits for the other node holds
nothing that the other node's own request needs here. Otherwise two people who
ask both nodes at once could stop each other.

A check without a target asks both collectors, less a retired one (MPOS-012).
One with a target asks that one alone: this node's own for a request of the
other node, or of a person.

Dependencies:
    vakr.app.collector.own_check, partner_work: The two parts.
    vakr.app.collector.background, recorder: The tasks, and the records.
    vakr.operations: The claims.

Safety:
    Writes the operation and nothing else: no state, no history, no discovery
    (MPOS-011). A check that fails inside ends ``failed``, and the others go on.

Example:
    >>> CheckRunner.__name__
    'CheckRunner'
"""

import asyncio
import logging
from collections.abc import Callable, Sequence

from vakr.app.collector.background import Background
from vakr.app.collector.own_check import OwnCheck
from vakr.app.collector.partner_work import PartnerWork
from vakr.app.collector.recorder import Recorder
from vakr.domain.check_answers import CheckAnswer
from vakr.domain.errors import StorageError
from vakr.domain.ids import CollectorId
from vakr.domain.inventory import Device
from vakr.domain.operations import Operation
from vakr.inventory.reads import retired_collectors
from vakr.operations import CollectorOperations
from vakr.operations.rules import check_refusal
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.replication.partner_operations import PartnerReply

_LOG = logging.getLogger(__name__)
NO_PARTNER = "this node has no other node to ask"
RETIRED = "this collector is retired, so it asks nothing"
WRONG_ID = "the other node answered under the ID of another collector"


class CheckRunner:
    """Claims queued checks and answers them."""

    def __init__(
        self, uow_factory: MetadataUnitOfWorkFactory, clock: Clock, own: OwnCheck,
        partner: PartnerWork, other: Callable[[], CollectorId | None],
    ) -> None:  # fmt: skip
        """Bind the runner to its two parts.

        Args:
            uow_factory: Opens metadata units of work.
            clock: UTC time.
            own: This collector's part.
            partner: The other node's.
            other: The other node's collector, as far as it is known here (blocking).

        Returns:
            None

        Raises:
            None
        """
        self._factory, self._clock, self._own = uow_factory, clock, own
        self._partner, self._other, self._me = partner, other, own.collector_id
        self._ops = CollectorOperations(uow_factory, clock, self._me)
        self._recorder, self._running = Recorder(self._ops), Background()
        self._gone: frozenset[CollectorId] = frozenset()

    async def start(self, waiting: Sequence[Operation]) -> int:
        """Claim the checks and answer them in the background.

        Args:
            waiting: Queued checks, oldest first.

        Returns:
            int: Checks started.

        Raises:
            StorageError: If the metadata store fails.
        """
        if not waiting:
            return 0
        # Read first: once a check is claimed, nothing may fail before it is answered.
        other = await asyncio.to_thread(self._other)
        found = await asyncio.to_thread(self._claim, waiting)
        asked = [op for op, device in found
                 if device is not None and op.target_id != self._me]  # fmt: skip
        # Before the first pull nobody is known there, and it is asked; a retired one is not.
        there = self._partner.configured and (other is not None or not self._gone)
        theirs = self._partner.ask(asked) if there else {}
        for op, device in found:
            self._running.start(self._run(op, device, theirs.get(op.id), other))
        return len(found)

    async def stop(self) -> None:
        """End every check; its operation stays ``running`` for restart recovery.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        await self._running.stop()
        await self._partner.stop()

    def _claim(self, waiting: Sequence[Operation]) -> list[tuple[Operation, Device | None]]:
        """Read the devices of the checks and claim each check (blocking).

        Args:
            waiting: Queued checks.

        Returns:
            list: Each claimed check with its device; ``None`` for a device that is gone. Where
            the store fails on the way, the claimed ones go on and the others stay queued.

        Raises:
            StorageError: If the metadata store can't be read, so nothing is claimed.
        """
        mine: list[tuple[Operation, Device | None]] = []
        with self._factory() as uow:
            devices = {op.device_id: uow.devices.get(op.device_id) for op in waiting}
            self._gone = retired_collectors(uow)
        for op in waiting:
            try:
                claimed = self._ops.claim(op)
            except StorageError as exc:
                _LOG.warning("cannot claim the check %s (%s); it waits", op.id, type(exc).__name__,
                             extra={"event_id": "operations.unavailable"})  # fmt: skip
                break
            if claimed is not None:
                mine.append((claimed, devices[op.device_id]))
        return mine

    async def _run(
        self, op: Operation, device: Device | None, theirs: asyncio.Future[PartnerReply] | None,
        other: CollectorId | None,
    ) -> None:  # fmt: skip
        """Answer one check and record it.

        Args:
            op: The running operation.
            device: Its device.
            theirs: The other node's reply to come, if it was asked.
            other: The other node's collector, as far as it is known here.

        Returns:
            None

        Raises:
            None
        """
        found: tuple[CheckAnswer, ...] = ()
        why = "removed from inventory" if device is None else check_refusal(device)
        if device is not None and why is None:
            try:
                found = await self._answers(op, device, theirs, other)
            except Exception as exc:  # noqa: BLE001 - one check must not take the others with it
                why = f"an error inside the collector ({type(exc).__name__})"
        if await self._recorder.record(op, found or None, why or NO_PARTNER):
            _LOG.info("check of device %s finished (operation %s)", op.device_id, op.id,
                      extra={"event_id": "operations.finished"})  # fmt: skip

    async def _answers(
        self, op: Operation, device: Device, theirs: asyncio.Future[PartnerReply] | None,
        other: CollectorId | None,
    ) -> tuple[CheckAnswer, ...]:  # fmt: skip
        """Collect the answer of each collector that the check asks.

        Args:
            op: The running operation.
            device: Its device.
            theirs: The other node's reply to come, if it was asked.
            other: The other node's collector, as far as it is known here.

        Returns:
            tuple[CheckAnswer, ...]: This collector's first. Empty when the check asks for
            another collector and nobody can be asked.

        Raises:
            None
        """
        asked_at, out = self._clock.now_utc(), []
        retired = self._me in self._gone
        if op.target_id == self._me and retired:
            return (CheckAnswer(self._me, asked_at, error=RETIRED),)
        if op.target_id in (None, self._me) and not retired:
            out.append(await self._own.check(device))  # the other node works meanwhile
        if theirs is None:  # nobody was asked: a check of every collector says whom it lacks
            if op.target_id is None and other is not None:
                out.append(CheckAnswer(other, asked_at, error=NO_PARTNER))
            return tuple(out)
        reply = await theirs
        answer, who = reply.answer, op.target_id or other
        if answer is not None and (answer.collector_id == self._me
                                   or op.target_id not in (None, answer.collector_id)):  # fmt: skip
            answer, reply = None, PartnerReply(error=WRONG_ID)
        if answer is None and who is not None:
            answer = CheckAnswer(who, asked_at, error=reply.error)
        if answer is None:  # never heard from, so there is no collector to name
            _LOG.warning("the check %s has no answer of the other node: %s", op.id, reply.error,
                         extra={"event_id": "operations.partner_failed"})  # fmt: skip
            return tuple(out)
        return (*out, answer)
