"""The collector's operation watcher: pick up what people ask for, record how it ends (DISC-010).

``OperationWatcher.watch`` runs beside the inventory watch, at the same
``change_poll_s`` (5 s) cadence. At start it fails the operations this
collector left ``running`` (it restarted during them). Each pass reads the
queued operations (one bounded indexed query, which also gives up those no
collector took in time) and claims them with a compare-and-set, so no other
collector can run them too:

- a check goes to ``CheckRunner`` at once, also while every discovery slot is
  busy: a check must not wait for a walk (MPOS-011);
- a rediscovery goes to ``ManualDiscoveryRunner.run_now`` while discovery has a
  free slot. The runner's hook records the result or the reason;
- a rediscovery of a device that only the other collector reads goes to that
  node (``WalkElsewhere``, MPOS-010).

Finished operations are purged hourly in bounded batches (Appendix E.32).

The API and the CLI never wait for any of this: they store the request
and answer with its ID (DISC-010).

Dependencies:
    asyncio: Worker threads and the stop event.
    vakr.operations: Claims, results, and purges.
    vakr.app.collector.discovery_manual, discovery_attempt: Manual runs and outcomes.
    vakr.app.collector.checks, walk_elsewhere: Checks, and the other node's discoveries.
    vakr.app.collector.recorder: The records of how they end.

Safety:
    Every metadata call runs in a worker thread; a failing metadata store
    only delays pickups (logged once) and never stops collection.

Example:
    >>> OperationWatcher.__name__
    'OperationWatcher'
"""

import asyncio
import contextlib
import logging
from collections.abc import Sequence
from functools import partial

from vakr.app.collector.checks import CheckRunner
from vakr.app.collector.discovery_attempt import Attempt
from vakr.app.collector.discovery_manual import ManualDiscoveryRunner
from vakr.app.collector.recorder import Recorder
from vakr.app.collector.walk_elsewhere import WalkElsewhere, Walker
from vakr.domain.ids import CollectorId, DeviceId
from vakr.domain.operations import Operation, OperationKind, OperationResult
from vakr.operations import CollectorOperations, result_of
from vakr.operations.limits import COLLECTOR_PURGE_INTERVAL_S, NOT_HERE_REASON, PLAN_LAG
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWorkFactory

_LOG = logging.getLogger(__name__)


class OperationWatcher:
    """Hands queued operations to whoever runs them, and records how they end.

    Attributes:
        started: Manual rediscoveries handed to discovery since start.
        checks: Runs the checks; ``None`` leaves them queued (tests of discovery alone).
        elsewhere: Hands a discovery to the other node; ``None`` only in tests of discovery alone.
    """

    checks: CheckRunner | None = None
    elsewhere: WalkElsewhere | None = None

    def __init__(
        self, runner: ManualDiscoveryRunner, uow_factory: MetadataUnitOfWorkFactory,
        collector_id: CollectorId, clock: Clock,
    ) -> None:  # fmt: skip
        """Bind the watcher to discovery and this collector's operations.

        Args:
            runner: The discovery runner.
            uow_factory: Opens metadata units of work.
            collector_id: This collector, which claims and runs.
            clock: UTC time for records; monotonic time for the purge cadence.

        Returns:
            None

        Raises:
            None
        """
        self._runner, self._clock = runner, clock
        self._ops = CollectorOperations(uow_factory, clock, collector_id)
        self._recorder = Recorder(self._ops)
        self._claimed: set[DeviceId] = set()
        self.started = 0

    async def watch(self, stop: asyncio.Event, interval_s: float) -> None:
        """Recover, then pick up queued operations every ``interval_s`` until ``stop``.

        Args:
            stop: Set at shutdown.
            interval_s: Seconds between passes (``change_poll_s``).

        Returns:
            None

        Raises:
            None
        """
        failing, purged_at = False, None
        while not stop.is_set():
            try:
                if purged_at is None:
                    await self._recover()
                    purged_at = self._clock.monotonic() - COLLECTOR_PURGE_INTERVAL_S
                await self.pass_once()
                if self._clock.monotonic() - purged_at >= COLLECTOR_PURGE_INTERVAL_S:
                    await asyncio.to_thread(self._ops.purge)
                    purged_at = self._clock.monotonic()
                failing = False
            except Exception as exc:  # noqa: BLE001 - pickups wait; collection goes on
                if not failing:
                    _LOG.warning("cannot read admin operations (%s); rediscoveries and checks wait",
                                 type(exc).__name__,
                                 extra={"event_id": "operations.unavailable"})  # fmt: skip
                failing = True
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), interval_s)
        for part in (self.elsewhere, self.checks):
            if part is not None:
                await part.stop()

    async def _recover(self) -> None:
        """Fail what this collector was running when it stopped (restart recovery).

        Args:
            None

        Returns:
            None

        Raises:
            StorageError: If the metadata store fails; the next pass retries.
        """
        failed = await asyncio.to_thread(self._ops.recover)
        if failed:
            _LOG.warning("%d admin operations were running when the collector stopped; "
                         "marked failed", failed,
                         extra={"event_id": "operations.recovered"})  # fmt: skip

    async def pass_once(self) -> int:
        """Start every queued check, and as many rediscoveries as discovery has free slots for.

        Args:
            None

        Returns:
            int: Operations started in this pass.

        Raises:
            StorageError: If the metadata store fails.
        """
        waiting = await asyncio.to_thread(self._ops.pending)
        checks = [op for op in waiting if op.kind is OperationKind.CHECK]
        started = 0 if self.checks is None else await self.checks.start(checks)
        return started + await self._discoveries(
            [op for op in waiting if op.kind is OperationKind.REDISCOVERY]
        )

    async def _discoveries(self, waiting: Sequence[Operation]) -> int:
        """Claim rediscoveries: for a free slot here, or for the other node.

        Args:
            waiting: Queued rediscoveries, oldest first.

        Returns:
            int: Operations started.

        Raises:
            StorageError: If the metadata store fails.
        """
        free, started = self._runner.free_slots(), 0
        away: list[Operation] = []
        try:
            for op in waiting:
                here = self._runner.discovers(op.device_id)
                if (here and started >= free) or op.device_id in self._claimed:
                    continue
                if not here and not self._runner.planned:
                    continue  # the first plan is not loaded yet: decide on a later pass
                who = await self._walker(op, here)
                if who is Walker.HERE and not here and self._just_asked(op):
                    continue  # turned on a moment ago: the next plan has the device
                claimed = await asyncio.to_thread(self._ops.claim, op)
                if claimed is None:
                    continue
                if who is Walker.THERE:
                    away.append(claimed)
                elif (
                    here
                    and who is Walker.HERE
                    and self._runner.run_now(op.device_id, partial(self._done, claimed))
                ):
                    self._claimed.add(op.device_id)
                    started += 1
                    self.started += 1
                    _LOG.info("manual rediscovery of device %s started (operation %s)",
                              op.device_id, op.id,
                              extra={"event_id": "operations.started"})  # fmt: skip
                else:
                    await self._record(claimed, None, NOT_HERE_REASON)
        finally:  # a store that fails on the way must not leave the claimed ones running
            if self.elsewhere is not None:
                self.elsewhere.send(away, self._record)
        return started + len(away)

    async def _walker(self, op: Operation, here: bool) -> Walker:
        """Say who shall walk a device.

        Args:
            op: The queued rediscovery.
            here: Whether the plan of this collector has the device.

        Returns:
            Walker: By the stored choice; by the plan alone in tests of discovery alone.

        Raises:
            StorageError: If the metadata store fails.
        """
        if self.elsewhere is None:
            return Walker.HERE if here else Walker.NOBODY
        return await asyncio.to_thread(self.elsewhere.walker, op)

    def _just_asked(self, op: Operation) -> bool:
        """Tell whether the plan may not have the device yet that a person asks for.

        Args:
            op: The queued rediscovery.

        Returns:
            bool: True for one of a person here, for ``PLAN_LAG`` after they asked.

        Raises:
            None
        """
        return op.target_id is None and self._clock.now_utc() - op.requested_at < PLAN_LAG

    async def _done(self, op: Operation, done: Attempt) -> None:
        """Record a manual rediscovery's outcome.

        Args:
            op: The running operation.
            done: How the discovery ended.

        Returns:
            None

        Raises:
            None
        """
        self._claimed.discard(op.device_id)
        result, error = None, done.why or "the rediscovery did not finish"
        if done.ok and done.found is not None and done.report is not None:
            report = done.report
            result = result_of(done.found, report.changes, report.capability_changes)
        await self._record(op, result, error)

    async def _record(self, op: Operation, result: OperationResult | None, error: str) -> None:
        """Record how a rediscovery ended, here or at the other node.

        Args:
            op: The running operation.
            result: Its counts, or ``None``.
            error: Why there are none.

        Returns:
            None

        Raises:
            None
        """
        if await self._recorder.record(op, result, error):
            _LOG.info("manual rediscovery of device %s %s (operation %s)", op.device_id,
                      "succeeded" if result else f"failed: {error}", op.id,
                      extra={"event_id": "operations.finished"})  # fmt: skip
