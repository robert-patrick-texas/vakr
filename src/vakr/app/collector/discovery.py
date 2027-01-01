"""Discovery inside the collector: first discovery and rediscovery, bounded (DISC-001/002).

``DiscoveryRunner`` runs at most ``discovery_concurrency`` discoveries at
once, outside the scheduler's workers, so a slow walk never delays a poll.
Answered ones go to ``InventorySource.record_discovery`` in a worker thread.

Due times follow ``vakr.app.collector.discovery_due``: a success waits a
whole rediscovery interval, even if inventory still has no plan for the
device; a failure backs off from 60 s to at most 1 h. Polling never waits
for discovery: a device without a plan still gets ICMP and ``sysUpTime.0``.
A device inventory no longer knows (``NotFoundError``) was removed
meanwhile; the next re-plan drops it, and it is not logged as a failure.

Dependencies:
    asyncio: Tasks and the wake event.
    vakr.app.collector: Plans, due times, the inventory contract, one attempt.

Safety:
    Bounded by ``discovery_concurrency``; ``stop`` cancels running walks,
    whose sessions close on cancellation.

Example:
    >>> DiscoveryRunner.__name__
    'DiscoveryRunner'
"""

import asyncio
import contextlib
from collections.abc import Awaitable, Callable, Collection, Iterable

from vakr.app.collector import discovery_due as due_rules
from vakr.app.collector.discovery_attempt import FAILED, GONE, OK, Attempt, attempt
from vakr.app.collector.discovery_due import Outcome, PolledAs, discoverable
from vakr.app.collector.discovery_events import DeviceFault, announce
from vakr.app.collector.inventory import InventorySource
from vakr.app.collector.plans import PlanBook
from vakr.app.collector.timings import ServiceTimings
from vakr.collectors.snmp.config import SnmpConfig, SummaryLookup
from vakr.domain.ids import DeviceId
from vakr.domain.inventory import Device
from vakr.ports.clock import Clock
from vakr.ports.snmp import SnmpSessionFactory
from vakr.scheduler.targets import PollTarget


class DiscoveryRunner:
    """Runs due discoveries, a bounded few at a time.

    Attributes:
        config: Current ``[snmp]`` settings; replaced on reload.
        credentials: Describes a credential without its secrets (E.51).
        on_plan: Awaited with a device ID after its plan changed.
        device_fault: Told of each incomplete discovery, for the recent problems (E.75).
        completed: Discoveries recorded since start.
        failed: Discoveries that got no answer or could not run.
        read_as: Each device's stored address and key, held until it is planned (E.48 #7).
    """

    def __init__(
        self, inventory: InventorySource, factory: SnmpSessionFactory, plans: PlanBook,
        clock: Clock, timings: ServiceTimings, collector_name: str,
    ) -> None:  # fmt: skip
        """Create an idle runner; ``replan`` gives it devices.

        Args:
            inventory: Where results are recorded.
            factory: Opens SNMP sessions.
            plans: Working plans, updated with each new plan.
            clock: Monotonic and UTC time.
            timings: Concurrency, spread, and backoff (E.27).
            collector_name: This collector, for the E.11 placement hash.

        Returns:
            None

        Raises:
            None
        """
        self._inventory, self._factory, self._plans = inventory, factory, plans
        self._clock, self._timings, self._name = clock, timings, collector_name
        self.config: SnmpConfig | None = None
        self.credentials: SummaryLookup | None = None
        self.on_plan: Callable[[DeviceId], Awaitable[None]] | None = None
        self.device_fault: DeviceFault | None = None
        self.completed = self.failed = 0
        self._targets: dict[DeviceId, PollTarget] = {}
        self._known: dict[DeviceId, Device] = {}
        self.read_as: dict[DeviceId, PolledAs] = {}
        self._due: dict[DeviceId, float] = {}
        self._intervals: dict[DeviceId, int] = {}
        self._outcomes: dict[DeviceId, Outcome] = {}
        self._running: dict[DeviceId, asyncio.Task[Attempt]] = {}
        self._unwalked: set[DeviceId] = set()  # as of the last re-plan (rule 7)
        self._wake = asyncio.Event()
        self._stopping = False

    def due_in(self, device_id: DeviceId) -> float | None:
        """Return seconds until a device's next discovery.

        Args:
            device_id: The device.

        Returns:
            float | None: Seconds (negative when overdue), or ``None`` when
            not scheduled for discovery.

        Raises:
            None
        """
        due = self._due.get(device_id)
        return None if due is None else due - self._clock.monotonic()

    def replan(self, targets: Iterable[PollTarget]) -> None:
        """Follow an inventory change: new devices get due times, removed ones are dropped.

        Args:
            targets: Every scheduled device.

        Returns:
            None

        Raises:
            None
        """
        every = {t.device_id: t for t in targets}
        found = {d: t for d, t in every.items() if discoverable(t)}
        due, intervals = dict[DeviceId, float](), dict[DeviceId, int]()
        unwalked: Collection[DeviceId] = getattr(self._inventory, "unwalked", ())
        for device_id, target in found.items():
            was, now = self._known.get(device_id, target.device), target.device
            walked = self.read_as.get(device_id, was.polled_as)  # held only for one not yet known
            if device_id in unwalked and device_id not in self._unwalked:
                walked = due_rules.NEVER
            interval = intervals[device_id] = due_rules.discovery_interval_s(now, self.config)
            moved = self._intervals.get(device_id, interval) != interval  # its own, or a reload's
            moved = moved and not self._outcomes.get(device_id, Outcome()).failures  # rule 1 stays
            keep = not moved and device_id in self._due and not due_rules.replaced(walked, now)
            due[device_id] = self._due[device_id] if keep else self._schedule(target, walked, moved)
        self._targets, self._due, self._intervals = found, due, intervals
        self._unwalked = {d for d in unwalked if d in found}
        self._outcomes = {d: o for d, o in self._outcomes.items() if d in found}
        # Kept while a device is out of discovery, so a change made then is rule 5 on its return.
        known = {d: k for d, k in self._known.items() if d in every}
        self._known = known | {d: t.device for d, t in found.items()}
        out = every.keys() - self._known.keys()
        self.read_as = {d: a for d, a in self.read_as.items() if d in out}
        self._wake.set()

    def _schedule(self, target: PollTarget, walked: PolledAs, moved: bool = False) -> float:
        """Return a device's next due time on the monotonic clock (``discovery_due`` rules).

        Args:
            target: The device.
            walked: The address and key as discovery last knew them: a new one is rule 5.
            moved: The device's interval changed (rule 6).

        Returns:
            float: Monotonic seconds.

        Raises:
            None
        """
        device_id, mono, t = target.device_id, self._clock.monotonic(), self._timings
        if due_rules.replaced(walked, target.device):
            return mono + due_rules.first_delay_s(self._name, device_id, t.discovery_spread_s)
        outcome = self._outcomes.get(device_id, Outcome())
        if outcome.failures:
            return mono + due_rules.retry_delay_s(
                outcome.failures, t.discovery_retry_min_s, t.discovery_retry_max_s
            )
        interval = due_rules.discovery_interval_s(target.device, self.config)
        if outcome.succeeded and not moved:
            return mono + interval  # even when inventory still has no plan (rule 2)
        if not outcome.succeeded and not self._plans.has(device_id):
            return mono + due_rules.first_delay_s(self._name, device_id, t.discovery_spread_s)
        wall = self._clock.now_utc().timestamp()
        return mono + (due_rules.rediscovery_at_s(wall, interval, self._name, device_id) - wall)

    async def run(self) -> None:
        """Start due discoveries until ``stop``.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        limit = self._timings.discovery_concurrency
        while not self._stopping:
            now = self._clock.monotonic()
            waiting = sorted((t, d) for d, t in self._due.items() if d not in self._running)
            for due, device_id in waiting:
                if due > now or len(self._running) >= limit:
                    break
                task = asyncio.create_task(self._discover(self._targets[device_id]))
                self._running[device_id] = task
            pending = [t for t, d in waiting if d not in self._running]
            # When every slot is busy, a finishing discovery sets the event.
            full = len(self._running) >= limit
            delay = None if full or not pending else max(0.0, min(pending) - now)
            self._wake.clear()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), delay)

    async def stop(self) -> None:
        """Stop starting discoveries and cancel the ones running (16.4 step 2).

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        self._stopping = True
        self._wake.set()
        tasks = list(self._running.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _discover(self, target: PollTarget) -> Attempt:
        """Discover one device, then record the outcome and the next due time.

        Args:
            target: The device.

        Returns:
            Attempt: How it ended.

        Raises:
            asyncio.CancelledError: When ``stop`` cancels it.
        """
        done = Attempt(FAILED, "an error inside the collector")
        try:
            done = await self._attempt(target)
        except Exception as exc:  # noqa: BLE001 - one device's failure must not stop discovery
            done = Attempt(FAILED, f"an error inside the collector ({type(exc).__name__})")
        finally:
            self._running.pop(target.device_id, None)
            self._settle(target, done)
            self._wake.set()
        return done

    def _settle(self, target: PollTarget, done: Attempt) -> None:
        """Record an outcome, log a change of state once, and schedule the next attempt.

        Args:
            target: The device.
            done: How the discovery ended.

        Returns:
            None

        Raises:
            None
        """
        device_id = target.device_id
        if done.status == GONE:  # removed meanwhile: never retried, and the re-plan agrees
            self._due.pop(device_id, None)
            self._targets.pop(device_id, None)
            return
        outcome = self._outcomes.setdefault(device_id, Outcome())
        announce(outcome, target, done, self._timings.discovery_retry_max_s, self.device_fault)
        if done.status == OK:
            outcome.failures, outcome.succeeded = 0, True
            self.completed += 1
        elif done.status == FAILED:
            outcome.failures += 1
            self.failed += 1
        if (current := self._targets.get(device_id)) is not None:  # a re-plan may have changed it
            lost = done.ok and device_id in getattr(self._inventory, "unwalked", ())  # rule 7
            walked = due_rules.NEVER if lost else target.device.polled_as
            self._due[device_id] = self._schedule(current, walked)

    async def _attempt(self, target: PollTarget) -> Attempt:
        """Walk the device, record an answered result, and adopt the new plan.

        Args:
            target: The device.

        Returns:
            Attempt: ``ok``, ``failed``, or ``gone`` (inventory no longer knows it).

        Raises:
            StorageError: If inventory cannot store the result.
        """
        device = target.device
        done = await attempt(self._inventory, self._factory, self._clock, self.config, device,
                             self.credentials)  # fmt: skip
        if done.report is not None and done.at is not None:
            self._plans.adopt(device.id, done.report.plan, done.at)
            if self.on_plan is not None:
                await self.on_plan(device.id)
        return done
