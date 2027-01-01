"""Work that this collector hands to the other node, and waits for (MPOS-010, MPOS-011, E.85).

``PartnerWork.ask`` takes claimed operations and sends their devices in one
request for each person and collector. One conversation follows what the other
node does with them, so a hundred devices cost one thread for a moment each
second and not a hundred. Each operation's future gets its reply as soon as it
is there. When nothing ends for the time in ``PATIENCE``, or the other node
can't be asked at all, every future that is still open gets the reason.

Dependencies:
    vakr.replication.partner_operations: The requests and their answers.
    vakr.replication.observation_status: Which collector the other node has.

Safety:
    Every request runs in a worker thread, ``CALLS_AT_ONCE`` at a time, so a
    node that hangs cannot take the threads that collection needs. No reply
    says anything of a device that the other node did not say itself.

Example:
    >>> PACE[OperationKind.CHECK], PATIENCE[OperationKind.CHECK]
    (1.0, 45.0)
"""

import asyncio
import logging
from collections import defaultdict
from collections.abc import Callable, Sequence
from itertools import batched
from typing import Any

from vakr.domain.catalog import Collector
from vakr.domain.ids import CollectorId, DeviceId, OperationId
from vakr.domain.operations import Operation, OperationKind
from vakr.operations.limits import MAX_CHECK_BATCH
from vakr.ports.clock import Clock
from vakr.replication.observation_status import ObservationPullStatus
from vakr.replication.partner_operations import Partner, PartnerReply, progress, start, trouble

_LOG = logging.getLogger(__name__)
PACE = {OperationKind.CHECK: 1.0, OperationKind.REDISCOVERY: 5.0}
"""Seconds between two reads of the other node's operations."""
PATIENCE = {OperationKind.CHECK: 45.0, OperationKind.REDISCOVERY: 600.0}
"""Seconds without any news after which the other node is given up (E.85)."""
CALLS_AT_ONCE = 2
REQUEST_TIMEOUT_S = 10.0
"""Socket timeout of one request: a person waits for the answer."""

type Replies = dict[DeviceId, asyncio.Future[PartnerReply]]
type _Ask = tuple[OperationKind, str, CollectorId | None]


def partner_collector(
    heard: ObservationPullStatus | None, collectors: Sequence[Collector], own: CollectorId
) -> CollectorId | None:
    """Return the other node's collector, as far as this node knows it.

    A node that was built again has a new collector, and the record of the old one stays. So
    the one that was heard from last counts, and among those never heard from the newest.

    Args:
        heard: The record of the newest observation pull.
        collectors: Every collector in metadata.
        own: This node's own.

    Returns:
        CollectorId | None: The collector; ``None`` before the first pull.

    Raises:
        None
    """
    sources = {} if heard is None else heard.sources

    def newest(c: Collector) -> tuple[str, int]:
        """Order by the newest observation, then by the age of the record (UUIDv7).

        Args:
            c: A collector.

        Returns:
            tuple[str, int]: The sort key.

        Raises:
            None
        """
        source = sources.get(str(c.id))
        return (source.newest_ts or "" if source else "", c.id.int)

    others = [c for c in collectors if c.enabled and c.id != own]
    return max(others, key=newest).id if others else None


class PartnerWork:
    """Asks the other node to do something for some devices, and waits for it."""

    def __init__(
        self, connect: Callable[[], Partner], clock: Clock, configured: Callable[[], bool]
    ) -> None:
        """Bind to the other node; nothing is sent yet.

        Args:
            connect: Builds the client from the current files (blocking); raises what is wrong.
            clock: Monotonic time.
            configured: Whether this node has another one.

        Returns:
            None

        Raises:
            None
        """
        self._connect, self._clock, self._configured = connect, clock, configured
        self._slots = asyncio.Semaphore(CALLS_AT_ONCE)
        self._tasks: set[asyncio.Task[None]] = set()

    @property
    def configured(self) -> bool:
        """Whether this node has another one to ask.

        Args:
            None

        Returns:
            bool: False on a single node.

        Raises:
            None
        """
        return self._configured()

    def ask(self, ops: Sequence[Operation]) -> dict[OperationId, asyncio.Future[PartnerReply]]:
        """Hand the devices of some operations over, and return at once.

        Args:
            ops: Claimed operations. The other node hears who asked, and the collector that is
                meant where the operation has a target.

        Returns:
            dict: The reply to come, by operation ID; each one gets a reply, whatever happens.

        Raises:
            None
        """
        loop = asyncio.get_running_loop()
        groups: dict[_Ask, list[Operation]] = defaultdict(list)
        for op in ops:
            groups[op.kind, op.requested_by, op.target_id].append(op)
        out: dict[OperationId, asyncio.Future[PartnerReply]] = {}
        for what, group in groups.items():
            for part in batched(group, MAX_CHECK_BATCH, strict=False):
                replies: Replies = {op.device_id: loop.create_future() for op in part}
                task = loop.create_task(self._talk(what, replies))
                self._tasks.add(task)
                task.add_done_callback(self._tasks.discard)
                out |= {op.id: replies[op.device_id] for op in part}
        return out

    async def stop(self) -> None:
        """End every conversation; the operations stay ``running`` for restart recovery.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        tasks = tuple(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _talk(self, what: _Ask, replies: Replies) -> None:
        """Ask once, then follow until every device has its reply.

        Args:
            what: The kind, who asked here, and the collector that is meant, if one is.
            replies: The futures.

        Returns:
            None

        Raises:
            None
        """
        kind, actor, collector = what
        why = "the other node did not answer"
        try:
            partner = await self._call(self._connect)
            ids, refused = await self._call(start, partner, kind, list(replies), actor, collector)
            for device, reply in refused.items():
                _settle(replies, device, reply)
            why = await self._follow(kind, partner, ids, replies)
        except Exception as exc:  # noqa: BLE001 - each device gets the reason
            why = trouble(exc)
            _LOG.warning("the other node did not take a %s: %s", kind.value, why,
                         extra={"event_id": "operations.partner_failed"})  # fmt: skip
        for device in replies:
            _settle(replies, device, PartnerReply(error=why))

    async def _follow(self, kind: OperationKind, partner: Partner, ids: dict[str, DeviceId],
                      replies: Replies) -> str:  # fmt: skip
        """Read the operations until each has ended, or nothing ends for too long.

        Args:
            kind: A check or a discovery.
            partner: The other node.
            ids: The device of each operation.
            replies: The futures.

        Returns:
            str: Why the devices that are left have no reply.

        Raises:
            None
        """
        news, last = self._clock.monotonic(), ""
        while ids:
            await asyncio.sleep(PACE[kind])
            ended: dict[str, PartnerReply] = {}
            try:
                ended, last = await self._call(progress, partner, tuple(ids)), ""
            except Exception as exc:  # noqa: BLE001 - one lost read is no reason to give up
                last = trouble(exc)
            for op_id, reply in ended.items():
                if (device := ids.pop(op_id, None)) is not None:
                    _settle(replies, device, reply)
                    news = self._clock.monotonic()
            if self._clock.monotonic() - news > PATIENCE[kind]:
                break
        return last or (f"the other node gave no answer within {PATIENCE[kind]:g} s: "
                        "is vakr-collector running there?")  # fmt: skip

    async def _call(self, work: Callable[..., Any], *args: object) -> Any:
        """Run one blocking request in a worker thread, when one is free for it.

        Args:
            work: The request.
            *args: Its arguments.

        Returns:
            Any: Its result.

        Raises:
            Exception: What it raises.
        """
        async with self._slots:
            return await asyncio.to_thread(work, *args)


def _settle(replies: Replies, device: DeviceId, reply: PartnerReply) -> None:
    """Give a device its reply, if it still waits for one.

    Args:
        replies: The futures.
        device: The device; one that was not asked for is left out.
        reply: The reply.

    Returns:
        None

    Raises:
        None
    """
    waiting = replies.get(device)
    if waiting is not None and not waiting.done():
        waiting.set_result(reply)
