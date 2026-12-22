"""Collector-side trouble the steps saw, for the health observation (OBS-002, invariant 2).

When the collector itself cannot do its job (no ICMP permission, a
credential that does not resolve, a name that does not resolve, a socket
that cannot open), the poll is recorded as unknown rather than as a device
fault. The scheduler counts exceptions; this tally also counts the failures
the steps report as data, so the collector-health observation can say
"degraded" for them, and remembers the collector state the ICMP math should
assume (E.1: 0 replies from an unhealthy collector is ``UNKNOWN``).

A step that raises is counted here too (``step_error``, wired as the
scheduler's ``PollSteps.on_error``), by step and exception type, with its
device: the period's counts and names feed the one ``collector.faults``
event of each health period and the recent-problems list (E.44).

Dependencies:
    collections.Counter: Counts by stable reason code.
    vakr.domain.enums: ``CollectorState``.
    vakr.app.collector.trouble, problems: The period, the gate, the list.

Safety:
    Reason codes are fixed strings; device names, never addresses or
    secrets. A dropped sample's reason names the ifIndex, the field, and
    the value the device sent; it reaches the log once an hour.

Example:
    >>> tally = FaultTally()
    >>> tally.fault("snmp_session"); tally.take_period().total
    1
"""

import logging
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field

from vakr.app.collector.problems import ProblemList
from vakr.app.collector.trouble import FaultPeriod, TracebackGate, log_traceback
from vakr.domain.enums import CollectorState
from vakr.domain.ids import PollId
from vakr.domain.timestamps import to_epoch_us
from vakr.ports.clock import SystemClock
from vakr.scheduler.steps import PollContext

_LOG = logging.getLogger("vakr.collector")


@dataclass(slots=True)
class FaultTally:
    """Collector-side failures by reason, for the period and since start.

    Attributes:
        lifetime: Failures since start, by reason code (step errors have their
            own scheduler counter).
        period: Failures since the last health observation, by kind, with devices.
        device_period: Device-side problems since then, such as an interface's
            value out of range: logged and listed, never the collector's state.
        unresolved_interfaces: Up/up interfaces skipped in the last poll of
            each device because their persistent identity is unresolved.
        state: Collector state from the scheduler at the last health tick.
        problems: The recent-problems list.
        gate: Lets each kind's traceback through once an hour.
        now_us: Wall clock for the problems list (epoch microseconds).
        monotonic: Clock for the traceback gate.
        reported: The state value the log last announced; a change is logged once.
    """

    lifetime: Counter[str] = field(default_factory=Counter)
    period: FaultPeriod = field(default_factory=FaultPeriod)
    device_period: FaultPeriod = field(default_factory=FaultPeriod)
    unresolved_interfaces: dict[object, int] = field(default_factory=dict)
    state: CollectorState = CollectorState.HEALTHY
    problems: ProblemList = field(default_factory=ProblemList)
    gate: TracebackGate = field(default_factory=TracebackGate)
    now_us: Callable[[], int] = lambda: to_epoch_us(SystemClock().now_utc())
    monotonic: Callable[[], float] = time.monotonic
    reported: str = "healthy"

    def fault(self, reason: str, device: str | None = None, *, raised: bool = False) -> None:
        """Count one collector-side failure.

        Args:
            reason: Stable code, such as ``icmp_not_sent`` or ``snmp_session``.
            device: The device's name, when known; it goes to the problems list.
            raised: The step raises next, so ``step_error`` counts it in the period.

        Returns:
            None

        Raises:
            None
        """
        self.lifetime[reason] += 1
        if raised:
            return
        self.period.add(reason, device)
        if device:
            self.problems.add(self.now_us(), device, reason)

    def device_fault(
        self, kind: str, device: str, detail: str = "", poll_id: PollId | None = None
    ) -> None:
        """Count a device-side problem: logged and listed, but the collector stays healthy.

        Args:
            kind: What the device did, such as ``snmp_stage2 sample_dropped``.
            device: The device's name.
            detail: Why, such as the value that can't be stored; logged once
                an hour for its kind, so the operator sees what the device sent.
            poll_id: The poll that ``detail`` is about, for that log line.

        Returns:
            None

        Raises:
            None
        """
        self.device_period.add(kind, device)
        self.problems.add(self.now_us(), device, kind)
        if detail and self.gate.due(kind, self.monotonic()):
            _LOG.warning("%s on %s, once an hour for this kind: %s", kind, device, detail,
                         extra={"event_id": "collector.sample_dropped",
                                "poll_id": poll_id})  # fmt: skip

    def step_error(self, phase: str, ctx: PollContext, exc: Exception) -> None:
        """Count a step that raised, and log its traceback once an hour for its kind.

        Args:
            phase: The step, such as ``stage2``.
            ctx: The poll.
            exc: What it raised.

        Returns:
            None

        Raises:
            None
        """
        kind, device = f"{phase} {type(exc).__name__}", ctx.target.device.name
        self.period.add(kind, device)
        self.problems.add(self.now_us(), device, kind)
        if self.gate.due(kind, self.monotonic()):
            log_traceback(kind, device, ctx.poll_id, exc)

    def take_period(self) -> FaultPeriod:
        """Return and reset the failures counted since the last call.

        Args:
            None

        Returns:
            FaultPeriod: The period's counts and devices.

        Raises:
            None
        """
        found, self.period = self.period, FaultPeriod()
        return found

    def take_device_period(self) -> FaultPeriod:
        """Return and reset the device-side problems counted since the last call.

        Args:
            None

        Returns:
            FaultPeriod: The period's counts and devices.

        Raises:
            None
        """
        found, self.device_period = self.device_period, FaultPeriod()
        return found

    def unresolved_total(self) -> int:
        """Return how many polled interfaces lack a persistent identity.

        Args:
            None

        Returns:
            int: The sum over devices of their latest count.

        Raises:
            None
        """
        return sum(self.unresolved_interfaces.values())
