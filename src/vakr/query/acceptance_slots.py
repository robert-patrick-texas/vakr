"""A device's slot timeline over a window, and the causes of a slot without data (MVP-ACC-10).

The scheduler records every slot it owns (SCHED-012, SCHED-017), so a
device's poll records, with the slots between them that have no record at
all, make its timeline. ``device_slots`` builds it; ``device_cause``
explains a slot whose poll produced no evidence, from the collector's and
the inventory's evidence (``acceptance_evidence``). Collector or storage
trouble is never a device cause (invariant 2): a missing record while the
collector was silent is ``collector_stopped``, not the device being down.

Dependencies:
    bisect: Slot lookups.
    vakr.domain, vakr.ports.telemetry.acceptance: Poll states and marks.
    vakr.query.acceptance_evidence, acceptance_limits.

Safety:
    Pure computation; one slot per interval of the window per device.

Example:
    >>> [s.at_us for s in device_slots([], (0, 180_000_000))]
    [0, 60000000, 120000000]
"""

from bisect import bisect_right
from collections.abc import Sequence
from enum import StrEnum
from typing import NamedTuple

from vakr.domain.enums import ObservationType, PollExecution
from vakr.domain.quality import Quality
from vakr.ports.telemetry.acceptance import PollMark
from vakr.query.acceptance_collector import CollectorEvidence
from vakr.query.acceptance_evidence import NOTHING_UNASKED, DeviceEvidence
from vakr.query.acceptance_limits import DEFAULT_INTERVAL_S, GAP_FACTOR, US


class GapCause(StrEnum):
    """Why a subject has no data in a slot (E.35 gap classes)."""

    COLLECTOR_STOPPED = "collector_stopped"
    COLLECTOR_BUSY = "collector_busy"
    COLLECTOR_FAULT = "collector_fault"
    STORAGE = "storage"
    TELEMETRY_LOSS = "telemetry_loss"
    POLL_OVERRUN = "poll_overrun"
    DEVICE_UNREACHABLE = "device_unreachable"
    SNMP_TIMEOUT = "snmp_timeout"
    SNMP_ERROR = "snmp_error"
    ADMIN_STATE = "admin_state"
    NOT_YET_DISCOVERED = "not_yet_discovered"
    INTERFACE_NOT_UP = "interface_not_up"
    INTERFACE_DOWN = "interface_down"
    INVENTORY_CHANGE = "inventory_change"
    HOST_RESTARTED = "host_restarted"
    UNEXPLAINED = "unexplained"


class SlotKind(StrEnum):
    """What a slot's record says, or that it has none."""

    RAN = "ran"
    CANCELLED = "cancelled"
    NO_RECORD = "no_record"
    NOT_ATTEMPTED = "not_attempted"
    OVERRUN = "overrun"
    FAILED = "failed"


DEVICE_GAP_KINDS = frozenset({SlotKind.NO_RECORD, SlotKind.NOT_ATTEMPTED, SlotKind.OVERRUN,
                              SlotKind.FAILED})  # fmt: skip
"""Slots whose poll produced no evidence at all: gaps of the device itself."""

_KIND = {
    PollExecution.COMPLETE: SlotKind.RAN, PollExecution.PARTIAL: SlotKind.RAN,
    PollExecution.RUNNING: SlotKind.RAN, PollExecution.CANCELLED: SlotKind.CANCELLED,
    PollExecution.FAILED: SlotKind.FAILED, PollExecution.MISSED_OVERRUN: SlotKind.OVERRUN,
    PollExecution.NOT_ATTEMPTED: SlotKind.NOT_ATTEMPTED,
    PollExecution.SCHEDULED: SlotKind.NOT_ATTEMPTED,
}  # fmt: skip
_POLLS = ObservationType.DEVICE_POLL.value


class Slot(NamedTuple):
    """One slot of a device's timeline.

    Attributes:
        at_us: The slot's scheduled time.
        interval_s: The interval in force.
        kind: What its record says.
        mark: The record, or ``None`` for a slot without one.
    """

    at_us: int
    interval_s: int
    kind: SlotKind
    mark: PollMark | None


def _fill(low: int, high: int, interval_s: int, out: list[Slot]) -> None:
    """Append the record-less slots strictly between two instants, one interval apart.

    Args:
        low: The earlier instant (a record or the window start).
        high: The later instant.
        interval_s: The interval in force.
        out: The timeline.

    Returns:
        None

    Raises:
        None
    """
    period = interval_s * US
    if high - low <= GAP_FACTOR * period:
        return
    at = low + period
    while at <= high - period // 2:
        out.append(Slot(at, interval_s, SlotKind.NO_RECORD, None))
        at += period


def device_slots(marks: Sequence[PollMark], window: tuple[int, int]) -> list[Slot]:
    """Build a device's timeline: its records, plus record-less slots before, between, after.

    Args:
        marks: Poll marks by scheduled time, inside the window.
        window: ``(start_us, end_us)``.

    Returns:
        list[Slot]: Slots by time; without records, one every ``DEFAULT_INTERVAL_S``.

    Raises:
        None
    """
    out: list[Slot] = []
    if not marks:
        period = DEFAULT_INTERVAL_S * US
        out.extend(Slot(at, DEFAULT_INTERVAL_S, SlotKind.NO_RECORD, None)
                   for at in range(window[0], window[1], period))  # fmt: skip
        return out
    first, period = marks[0], marks[0].interval_s * US
    if first.scheduled_us - window[0] > GAP_FACTOR * period:
        lead = (first.scheduled_us - window[0]) // period
        out.extend(Slot(first.scheduled_us - k * period, first.interval_s, SlotKind.NO_RECORD,
                        None) for k in range(lead, 0, -1))  # fmt: skip
    times = [m.scheduled_us for m in marks]
    times.append(window[1] + marks[-1].interval_s * US)
    previous = None
    for i, mark in enumerate(marks):
        at = times[i]
        if at == previous:
            continue  # a slot recorded twice is one slot (the schedule report counts it)
        previous = at
        out.append(Slot(at, mark.interval_s, _KIND[mark.execution], mark))
        if times[i + 1] - at > GAP_FACTOR * mark.interval_s * US:
            _fill(at, times[i + 1], mark.interval_s, out)
    if out and (out[0].at_us < window[0] or out[-1].at_us >= window[1]):
        return [s for s in out if window[0] <= s.at_us < window[1]]
    return out


def slot_index(times: Sequence[int], at_us: int) -> int:
    """Return the index of the slot an observation at ``at_us`` belongs to (latest at or before).

    Args:
        times: The timeline's slot times, ``[s.at_us for s in slots]``.
        at_us: The observation time.

    Returns:
        int: The index, or -1 before the first slot.

    Raises:
        None
    """
    return bisect_right(times, at_us) - 1


def _stopped(collector: CollectorEvidence, at_us: int, period_us: int) -> GapCause:
    """Name a stop: a host restart when the boot ID changed across it, else the collector's.

    Args:
        collector: The collector's evidence.
        at_us: The slot's time.
        period_us: The slot's poll interval.

    Returns:
        GapCause: ``host_restarted`` or ``collector_stopped`` (E.45 #40).

    Raises:
        None
    """
    if collector.rebooted(at_us, period_us):
        return GapCause.HOST_RESTARTED
    return GapCause.COLLECTOR_STOPPED


def _recorded_cause(slot: Slot, collector: CollectorEvidence) -> GapCause:
    """Explain a slot whose record says the poll overran, failed, or was not attempted.

    Args:
        slot: The slot (it has a record).
        collector: The collector's evidence.

    Returns:
        GapCause: The cause.

    Raises:
        None
    """
    at, period = slot.at_us, slot.interval_s * US
    flags = slot.mark.quality if slot.mark is not None else Quality.NONE
    if slot.kind is SlotKind.OVERRUN:
        return GapCause.POLL_OVERRUN
    if slot.kind is SlotKind.FAILED:
        degraded = flags & Quality.COLLECTOR_DEGRADED
        return GapCause.COLLECTOR_FAULT if degraded else GapCause.DEVICE_UNREACHABLE
    if collector.spool_full(at, period):
        return GapCause.STORAGE
    if collector.stopping(at, period):
        return _stopped(collector, at, period)
    return GapCause.COLLECTOR_BUSY


def device_cause(
    slot: Slot, collector: CollectorEvidence, device: DeviceEvidence,
    quiet: tuple[int, int] = NOTHING_UNASKED,
) -> GapCause:  # fmt: skip
    """Explain a slot whose poll produced no evidence (a kind in ``DEVICE_GAP_KINDS``).

    Args:
        slot: The slot.
        collector: The collector's evidence.
        device: The device's inventory evidence.
        quiet: The stretch in which the collector was not to poll it (``unasked``).

    Returns:
        GapCause: The first cause the evidence supports, else ``unexplained``.

    Raises:
        None
    """
    # A device that did not exist yet, or was not scheduled, expected no poll at
    # all, so the inventory explains the slot before the collector's state does.
    at = slot.at_us
    if slot.kind is not SlotKind.NO_RECORD:
        cause = _recorded_cause(slot, collector)
    elif device.created_us > at:
        cause = GapCause.INVENTORY_CHANGE
    elif device.offline_since(at) or quiet[0] <= at < quiet[1]:
        cause = GapCause.ADMIN_STATE
    elif collector.loss(at, _POLLS) is not None:
        cause = GapCause.TELEMETRY_LOSS
    elif collector.waits(at, slot.interval_s * US):
        cause = GapCause.STORAGE  # it polled, and the store has not taken the result (E.95)
    elif collector.stopping(at, slot.interval_s * US):
        lagging = not collector.local and collector.silent_to_end(at)
        cause = GapCause.STORAGE if lagging else _stopped(collector, at, slot.interval_s * US)
    else:
        cause = GapCause.UNEXPLAINED
    return cause
