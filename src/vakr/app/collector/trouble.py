"""Collector trouble in words: one summary event a health period, tracebacks once an hour (E.44).

When the collector itself fails (a step raises, a name does not resolve, a
socket cannot open), the operator must see what failed and where. A log line
per device is no good: with 1,000 failing devices the journal would get
1,000 lines a minute. So:

* ``FaultPeriod`` counts one health period's failures by kind and keeps the
  devices; ``summary_text`` names at most ``NAMES_SHOWN`` of them ("and N
  more"), and the health tick logs it once as ``collector.faults``;
* ``TracebackGate`` lets the traceback of a step's exception reach the log
  once an hour for each kind (step and exception type);
* ``vakr.app.collector.problems`` keeps the recent-problems list and the
  ``trouble.json`` file that other processes read.

Dependencies:
    collections, traceback, logging: Counting and the log events.
    vakr.domain.polls: ``TROUBLED``, the states that log at WARNING.

Safety:
    Holds device names, kind codes, and times. A traceback goes to the log
    as message text, so the service's redaction filter masks known secrets
    in it; the journal formatter would print only the exception type.
    Every structure is bounded (E.44 #14).

Example:
    >>> period = FaultPeriod()
    >>> period.add("snmp_stage2 ValidationError", "stack-1.example.net")
    >>> summary_text(period, 60).split(" (")[0]
    '1 collector-side failure in the last 60 s'
"""

import logging
import traceback
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from vakr.domain.ids import PollId
from vakr.domain.polls import TROUBLED

_LOG = logging.getLogger("vakr.collector")

NAMES_SHOWN = 5
"""Device names one summary event names at most; the rest are counted (E.44 #13)."""
KINDS_SHOWN = 4
"""Kinds a reason or summary lists by count; the rest are summed as ``other`` (E.44 #13)."""
TRACEBACK_EVERY_S = 3600.0
"""A kind's traceback is logged at most once in this many seconds (E.44 #16)."""
TRACE_KINDS = 256
"""Kinds the traceback gate remembers; a new kind past this bound gets no traceback."""


@dataclass(slots=True)
class FaultPeriod:
    """Collector-side failures of one health period.

    Attributes:
        counts: Failures by kind, such as ``snmp_transport`` or ``stage2 ValidationError``.
        devices: Devices with a failure, in the order first seen (bounded by
            the devices scheduled).
    """

    counts: Counter[str] = field(default_factory=Counter)
    devices: dict[str, None] = field(default_factory=dict)

    def add(self, kind: str, device: str | None) -> None:
        """Count one failure.

        Args:
            kind: What failed.
            device: The device's name, when the failure has one.

        Returns:
            None

        Raises:
            None
        """
        self.counts[kind] += 1
        if device:
            self.devices.setdefault(device)

    @property
    def total(self) -> int:
        """Failures in the period.

        Args:
            None

        Returns:
            int: The sum over kinds.

        Raises:
            None
        """
        return sum(self.counts.values())


def counts_text(counts: Mapping[str, int]) -> str:
    """List counts by kind, largest first, at most ``KINDS_SHOWN`` then ``other``.

    Args:
        counts: Count by kind.

    Returns:
        str: Such as ``"snmp_transport 10, other 2"``.

    Raises:
        None
    """
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    parts = [f"{kind} {n}" for kind, n in ranked[:KINDS_SHOWN]]
    if rest := sum(n for _, n in ranked[KINDS_SHOWN:]):
        parts.append(f"other {rest}")
    return ", ".join(parts)


def names_text(names: Iterable[str], total: int) -> str:
    """Name at most ``NAMES_SHOWN`` devices and count the rest.

    Args:
        names: Device names, in order.
        total: How many devices there are.

    Returns:
        str: Such as ``"a, b and 3 more"``.

    Raises:
        None
    """
    shown = [name for name, _ in zip(names, range(NAMES_SHOWN), strict=False)]
    more = total - len(shown)
    return ", ".join(shown) + (f" and {more} more" if more > 0 else "")


def failures_text(counts: Mapping[str, int], period_s: float, side: str = "collector") -> str:
    """Say how many failures a period had, by kind (E.44 #10).

    Args:
        counts: Count by kind.
        period_s: The period's length.
        side: ``collector``, or ``device`` for device-side problems.

    Returns:
        str: Such as ``"12 collector-side failures in the last 60 s (snmp_transport 10, other 2)"``.

    Raises:
        None
    """
    total = sum(counts.values())
    noun = "failure" if total == 1 else "failures"
    return f"{total} {side}-side {noun} in the last {period_s:.0f} s ({counts_text(counts)})"


def summary_text(period: FaultPeriod, period_s: float, side: str = "collector") -> str:
    """The ``collector.faults`` event's text: counts by kind and a few devices.

    Args:
        period: The period's failures.
        period_s: The period's length.
        side: ``collector``, or ``device`` for device-side problems.

    Returns:
        str: One line, bounded whatever the number of devices.

    Raises:
        None
    """
    text = failures_text(period.counts, period_s, side)
    if period.devices:
        text += f"; devices: {names_text(period.devices, len(period.devices))}"
    return text


def log_summary(period: FaultPeriod, period_s: float, side: str = "collector") -> None:
    """Log one ``collector.faults`` event for a period with failures.

    Args:
        period: The period's failures.
        period_s: The period's length.
        side: ``collector``, or ``device`` for device-side problems.

    Returns:
        None

    Raises:
        None
    """
    if period.total:
        _LOG.warning("%s", summary_text(period, period_s, side),
                     extra={"event_id": "collector.faults"})  # fmt: skip


def log_state(state: str, reasons: Sequence[str]) -> None:
    """Log a change of the collector's state, with its reasons (E.44 #12).

    Args:
        state: The new state's value.
        reasons: Why; empty when healthy.

    Returns:
        None

    Raises:
        None
    """
    why = f": {'; '.join(reasons)}" if reasons else ""
    level = logging.WARNING if state in TROUBLED else logging.INFO
    _LOG.log(level, "collector is %s%s", state, why, extra={"event_id": "collector.state"})


class TracebackGate:
    """Lets a kind's traceback through once in ``TRACEBACK_EVERY_S`` (E.44 #16)."""

    def __init__(self, every_s: float = TRACEBACK_EVERY_S) -> None:
        """Start with no kind logged.

        Args:
            every_s: Seconds between two tracebacks of one kind.

        Returns:
            None

        Raises:
            None
        """
        self._every, self._last = every_s, dict[str, float]()

    def due(self, kind: str, now_s: float) -> bool:
        """Tell whether this kind's traceback may be logged now, and note it if so.

        Args:
            kind: Step and exception type.
            now_s: Monotonic seconds.

        Returns:
            bool: True once per kind and interval, while fewer than ``TRACE_KINDS`` are known.

        Raises:
            None
        """
        last = self._last.get(kind)
        if last is None and len(self._last) >= TRACE_KINDS:
            return False
        if last is not None and now_s - last < self._every:
            return False
        self._last[kind] = now_s
        return True


def log_traceback(kind: str, device: str, poll_id: PollId, exc: BaseException) -> None:
    """Log a step's traceback as message text, so the redaction filter masks secrets in it.

    Args:
        kind: Step and exception type.
        device: The device's name.
        poll_id: The poll whose step raised.
        exc: The exception.

    Returns:
        None

    Raises:
        None
    """
    text = "".join(traceback.format_exception(exc)).rstrip()
    _LOG.error("%s on %s; traceback, once an hour for this kind: %s", kind, device, text,
               extra={"event_id": "collector.step_failed", "poll_id": poll_id})  # fmt: skip
