"""Which steps of a bucketed series were measured only in part (E.78 #6, RATE-004, SNMP-006).

The value of a step is the mean of the polls that exist. A port that goes down in the
middle of a step leaves a mean of the time before, and it looks like that of the whole
step. For one interface that is right. A sum needs to know, because the traffic of
that port may have moved to the others for the rest of the step.

A step is measured in part where polls are missing for sure:

- it touches a gap, by the times of its samples (E.19), and lacks a poll or more; or
- it lacks ``GAP_FACTOR`` polls or more, wherever they were.

So one late poll, or one lost poll inside a step, marks nothing.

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


@dataclass(frozen=True, slots=True)
class PartialStepView:
    """A step of a series in which polls are missing.

    Attributes:
        t: The ``t`` of its point (UTC).
        measured: The share of the step that was measured, above 0 and below 1.
    """

    t: datetime
    measured: float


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
    near = timedelta(seconds=GAP_FACTOR * interval_s)
    steps = [(p, p.first, p.last, p.valid) for p in points
             if p.value is not None and p.first and p.last and p.valid]  # fmt: skip
    out: list[PartialStepView] = []
    for i, (point, first, last, valid) in enumerate(steps):
        width = next(s.bucket_seconds or 1 for s in spans if point.timestamp < s.end)
        begun = point.timestamp.timestamp()
        end = min(begun // width * width + width, window.end.timestamp())
        due = (end - begun) / interval_s
        before = steps[i - 1][2] if i else window.start
        after = steps[i + 1][1] if i + 1 < len(steps) else window.end
        at_gap = first - before > near or after - last > near
        if due - valid >= (1 if at_gap else GAP_FACTOR):
            out.append(PartialStepView(point.timestamp, round(valid / due, 3)))
    return tuple(out) or None
