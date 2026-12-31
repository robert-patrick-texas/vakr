"""Which steps of a bucketed series were measured only in part (E.78 #6, RATE-004, SNMP-006).

The value of a step is the mean of the polls that exist. A port that goes down in the
middle of a step leaves a mean of the time before, and it looks like that of the whole
step. For one interface that is right. A sum needs to know, because the traffic of
that port may have moved to the others for the rest of the step.

A step is measured in part where polls are missing for sure:

- it touches a gap, by the times of its samples (E.19), and lacks a poll or more; or
- it lacks ``GAP_FACTOR`` polls or more, wherever they were.

So one late poll, or one lost poll inside a step, marks nothing. Neither does the newest
poll while it may be on its way to the store.

The interval in force is that of now. An older step may be from before a change of it, and
is then polled as often as the steps on one of its sides (``_due``).

Dependencies:
    vakr.domain.series: Points with the times and the number of their samples.
    vakr.query.history_limits: The gap factor.

Safety:
    Pure, and one pass over the points of a series.

Example:
    >>> from datetime import UTC, datetime
    >>> from vakr.domain.enums import SeriesSource
    >>> t = datetime(2026, 1, 1, tzinfo=UTC)
    >>> p = SeriesPoint(t, 5.0, first=t, last=t + timedelta(seconds=60), valid=2)
    >>> hour = TimeWindow(t, t + timedelta(hours=1))
    >>> spans = [SeriesResolution(SeriesSource.NATIVE, hour.start, hour.end, 300)]
    >>> [s.measured for s in partial_steps([p], hour, spans, 60.0) or ()]
    [0.4]
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from vakr.domain.series import SeriesPoint, SeriesResolution, TimeWindow
from vakr.query.history_limits import GAP_FACTOR

_BESIDE = 2
"""Steps on each side of one that tell how often it was polled (E.78 #10)."""

_ON_ITS_WAY = 2
"""Intervals that the newest sample may be old before the poll after it is a missing one: the
next one is then due too (E.78 #10)."""


@dataclass(frozen=True, slots=True)
class PartialStepView:
    """A step of a series in which polls are missing.

    Attributes:
        t: The ``t`` of its point (UTC).
        measured: The share of the step that was measured, above 0 and below 1.
    """

    t: datetime
    measured: float


def _due(paces: Sequence[float], i: int, valid: int, length: float, now: float) -> float:
    """Tell how many polls a step should hold.

    The interval of now may be wrong for an old step. A step beside a change of the interval
    has the pace of the steps on one of its sides, and one with an outage is slower than those
    on both. So the slower side counts, or the pace of the step itself where that is faster.

    Args:
        paces: Polls for each second of every step with a value, in time order.
        i: Which step.
        valid: The polls that it holds.
        length: Its seconds inside the window.
        now: Polls for each second by the interval in force.

    Returns:
        float: The polls. More than by the interval of now only where they clearly came more
        often: the edges of a step alone can add one, which is then taken off again.

    Raises:
        None
    """
    after = paces[i + 1 : i + 1 + _BESIDE]
    if len(after) < _BESIDE:  # the newest steps are not full yet, so they say too little
        after = [*after, now]
    sides = paces[max(i - _BESIDE, 0) : i], after
    held = max(valid, length * max(paces[i], min(max(side) for side in sides if side)))
    more = held >= GAP_FACTOR * length * now + 1
    return max(held - 1, valid) if more else min(length * now, held)


def partial_steps(
    points: Sequence[SeriesPoint], window: TimeWindow, spans: Sequence[SeriesResolution],
    interval_s: float,
) -> tuple[PartialStepView, ...] | None:  # fmt: skip
    """Find the steps that were measured only in part.

    Args:
        points: The points of a series, in time order. One of single samples has no steps.
        window: The window: it may cut the first and the last step.
        spans: The spans of the series, with the width of the steps in each.
        interval_s: The poll interval in force.

    Returns:
        tuple[PartialStepView, ...] | None: Those steps, earliest first; ``None`` without any.

    Raises:
        None
    """
    interval = timedelta(seconds=interval_s)
    steps = [(p.timestamp, p.first, p.last, p.valid,
              next(s.bucket_seconds or 1 for s in spans if p.timestamp < s.end))
             for p in points if p.value is not None and p.first and p.last and p.valid]  # fmt: skip
    now = 1 / interval_s
    # Polls that follow each other as they do now show it, also where the rest of the step has none.
    paces = [max(valid / width, min(now, (valid - 1) / max((last - first).total_seconds(), 1)))
             for _, first, last, valid, width in steps]  # fmt: skip
    out: list[PartialStepView] = []
    for i, (t, first, last, valid, width) in enumerate(steps):
        before = steps[i - 1][2] if i else window.start
        after = steps[i + 1][1] if i + 1 < len(steps) else window.end
        if after == window.end and after - last <= _ON_ITS_WAY * interval:
            after = min(after, last + interval)
        begun = t.timestamp()
        length = min(begun // width * width + width, after.timestamp()) - begun
        due = _due(paces, i, valid, length, now)
        near = timedelta(seconds=GAP_FACTOR * length / due)
        begins = first - before > near
        if (
            begins
        ):  # a poll is due in each interval before the first one, also in a step not full yet
            due = max(due, valid + int((first - t).total_seconds() * due / length))
        if due - valid >= (1 if begins or after - last > near else GAP_FACTOR):
            out.append(PartialStepView(t, round(valid / due, 3)))
    return tuple(out) or None
