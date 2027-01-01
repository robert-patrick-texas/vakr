"""MVP-ACC-01 from poll records: on-time starts, same-device overlap, drift, and workload (E.35).

Every scheduled slot leaves a ``DevicePoll`` record (SCHED-012, SCHED-017),
so the scheduler's punctuality is measured from the records themselves:
start offset = ``started_at - scheduled_at``. Every slot of every device
that vakr polls counts toward the on-time share, whatever the device's
health, Maintenance included (E.51). The one slot left out is one the
scheduler skipped because the same device's previous poll was still
running (``MISSED_OVERRUN``, SCHED-012). A slot that was not attempted
for lack of capacity counts against the share: collector capacity is what
the criterion tests.

Dependencies:
    vakr.domain: Poll execution states.
    vakr.ports.telemetry.acceptance: ``PollMark``.
    vakr.query.acceptance_drift, acceptance_limits, acceptance_views.

Safety:
    Pure computation over marks the caller read.

Example:
    >>> from vakr.domain.quality import Quality
    >>> m = PollMark(0, 60, PollExecution.MISSED_OVERRUN, Quality.NOT_ATTEMPTED, None, None)
    >>> left_out(m)
    'previous_poll_running'
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from itertools import pairwise

from vakr.domain.enums import PollExecution
from vakr.ports.telemetry.acceptance import PollMark
from vakr.query.acceptance_drift import DayTally, phase_error
from vakr.query.acceptance_evidence import NOTHING_UNASKED
from vakr.query.acceptance_limits import (
    GAP_FACTOR,
    ON_TIME_TOLERANCE_US,
    US,
)
from vakr.query.acceptance_views import Overlap

MAX_OVERLAP_ROWS = 100
"""Overlaps listed per collector; every one is counted."""


def left_out(mark: PollMark) -> str | None:
    """Return why a slot is left out of the on-time share (E.51), or ``None`` when it counts.

    Args:
        mark: The slot's record.

    Returns:
        str | None: ``previous_poll_running`` for a slot skipped because the
        device's previous poll was still running (SCHED-012), else ``None``.

    Raises:
        None
    """
    if mark.execution is PollExecution.MISSED_OVERRUN:
        return "previous_poll_running"
    return None


@dataclass(slots=True)
class ScheduleTally:
    """Running counts of one collector's slots, device by device.

    Attributes:
        records: Poll records seen.
        counted: Slots that count toward the on-time share.
        on_time: Of those, started within the tolerance.
        late: Started outside it.
        missed: Never started.
        excluded: Slots left out, by reason.
        intervals: Records by effective interval.
        offsets_ok: Counted slots at the reference interval, or not.
        overlaps: Overlapping polls.
        overlap_rows: The first overlaps.
        duplicates: Slots recorded twice.
        unrecorded: Slots with no record between or around records.
        devices: Devices with records.
        days: Per-day offsets and phases.
    """

    records: int = 0
    counted: int = 0
    on_time: int = 0
    late: int = 0
    missed: int = 0
    excluded: Counter[str] = field(default_factory=Counter)
    intervals: Counter[int] = field(default_factory=Counter)
    offsets_ok: Counter[bool] = field(default_factory=Counter)
    overlaps: int = 0
    overlap_rows: list[Overlap] = field(default_factory=list)
    duplicates: int = 0
    unrecorded: int = 0
    devices: int = 0
    days: DayTally = field(default_factory=DayTally)

    def add_device(
        self, name: str, marks: Sequence[PollMark], window: tuple[int, int], reference_s: int,
        quiet: tuple[int, int] = NOTHING_UNASKED,
    ) -> None:  # fmt: skip
        """Count one device's records, oldest first.

        Args:
            name: Device name, for overlap rows.
            marks: The device's poll marks in the window, by scheduled time.
            window: ``(start_us, end_us)`` of the report.
            reference_s: The reference interval in seconds.
            quiet: The stretch in which the collector was not to poll it (``unasked``).

        Returns:
            None

        Raises:
            None
        """
        if not marks:
            return
        self.devices += 1
        self.unrecorded += unrecorded_slots(marks, window, quiet)
        previous: PollMark | None = None
        last_slot: int | None = None
        anchor = (marks[0].scheduled_us, marks[0].interval_s)
        for mark in marks:
            self.records += 1
            self.intervals[mark.interval_s] += 1
            if last_slot == mark.scheduled_us:
                self.duplicates += 1
            last_slot = mark.scheduled_us
            if mark.interval_s != anchor[1]:
                anchor = (mark.scheduled_us, mark.interval_s)
            self._overlap(name, previous, mark)
            self._slot(mark, anchor, reference_s)
            if mark.started_us is not None:
                previous = mark

    def _overlap(self, name: str, previous: PollMark | None, mark: PollMark) -> None:
        """Count a poll that started before the device's previous poll finished.

        Args:
            name: Device name.
            previous: The latest earlier poll that started.
            mark: This poll.

        Returns:
            None

        Raises:
            None
        """
        if previous is None or previous.completed_us is None or mark.started_us is None:
            return
        if mark.started_us < previous.completed_us:
            self.overlaps += 1
            if len(self.overlap_rows) < MAX_OVERLAP_ROWS:
                at = datetime.fromtimestamp(mark.scheduled_us / US, UTC)
                ms = (previous.completed_us - mark.started_us) / 1_000
                self.overlap_rows.append(Overlap(name, at, ms))

    def _slot(self, mark: PollMark, anchor: tuple[int, int], reference_s: int) -> None:
        """Count one slot toward the on-time share, or as left out.

        Args:
            mark: The slot's record.
            anchor: The device's reference slot and interval for phase.
            reference_s: The reference interval.

        Returns:
            None

        Raises:
            None
        """
        reason = left_out(mark)
        if reason is not None:
            self.excluded[reason] += 1
            return
        self.counted += 1
        self.offsets_ok[mark.interval_s == reference_s] += 1
        if mark.started_us is None:
            self.missed += 1
            return
        offset = mark.started_us - mark.scheduled_us
        if abs(offset) <= ON_TIME_TOLERANCE_US:
            self.on_time += 1
        else:
            self.late += 1
        phase = phase_error(mark.scheduled_us, anchor[0], anchor[1] * US)
        self.days.add(mark.scheduled_us, offset, phase)


def unrecorded_slots(
    marks: Sequence[PollMark], window: tuple[int, int], quiet: tuple[int, int] = NOTHING_UNASKED
) -> int:
    """Count slots with no record before, between, and after a device's records.

    Args:
        marks: The device's marks, by scheduled time.
        window: ``(start_us, end_us)``.
        quiet: The stretch in which no poll was due.

    Returns:
        int: Slots inferred from the interval in force.

    Raises:
        None
    """
    count = 0
    edges = [(window[0], marks[0].scheduled_us, marks[0].interval_s)]
    edges += [(a.scheduled_us, b.scheduled_us, a.interval_s) for a, b in pairwise(marks)]
    edges.append((marks[-1].scheduled_us, window[1], marks[-1].interval_s))
    for low, high, interval_s in edges:
        period = interval_s * US
        span = high - low - max(0, min(high, quiet[1]) - max(low, quiet[0]))
        if span > GAP_FACTOR * period:
            count += round(span / period) - 1
    return count
