"""One time grid for the graphs of many subjects, so that they line up (E.60 #11, #12, 10.6).

A page that puts the pings of a site above the traffic of its circuits needs
both on the same steps. A single graph picks its own: one point for each poll
over an hour, buckets over a day. On a shared grid every series is bucketed, and
the step follows from the window and the point cap alone, never from a device.
Two requests with the same window and cap therefore have the same steps.

A device that is polled every 5 minutes has no poll in most steps of 2 minutes.
Such a step is no gap, so it gives no point. A step in which a poll was due and
nothing was stored stays a point without a value.

Dependencies:
    vakr.domain.downsampling: The ladder of widths.
    vakr.query.history_requests, history_views: Requests and the grid as shown.

Safety:
    At most ``GRID_POINTS`` points for each series and ``BATCH_MAX_SPAN`` of time.

Example:
    >>> from datetime import UTC, datetime
    >>> now = datetime(2026, 10, 20, 12, 1, tzinfo=UTC)
    >>> request, grid = grid_request(GraphRequest(), now, None)
    >>> grid.step_seconds, grid.start.minute, request.step_s
    (300, 0, 300)
"""

from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Protocol

from vakr.domain.downsampling import LADDER_S, ladder_width
from vakr.domain.errors import ValidationError
from vakr.domain.rollups import ROLLUP_BUCKET_SECONDS, bucket_start
from vakr.domain.series import TimeWindow
from vakr.query.history_limits import BATCH_MAX_SPAN, GRID_LEAST_STEP_S, GRID_POINTS
from vakr.query.history_requests import GraphRequest, SourceChoice, TimeRange
from vakr.query.history_views import GridView
from vakr.query.poll_intervals import PollIntervals


def _cap(window: TimeWindow, step: int) -> int:
    """Return the point cap for which the ladder gives a step, two spare points included.

    Args:
        window: The window.
        step: The step in seconds.

    Returns:
        int: The cap.

    Raises:
        None
    """
    return int(-(-window.duration.total_seconds() // step)) + 2


def grid_request(
    request: GraphRequest, now: datetime, horizon: datetime | None
) -> tuple[GraphRequest, GridView]:
    """Put a request on the shared grid of its window.

    Args:
        request: Range, source, collector and point cap.
        now: Reference time (UTC).
        horizon: Where native results begin; an older part comes from 15-minute rollups.

    Returns:
        tuple[GraphRequest, GridView]: The request with a fixed window and step, and the grid.

    Raises:
        ValidationError: If the range is out of bounds or longer than 7 days.
    """
    window, preset = request.range.resolve(now)
    fits = ladder_width(window.duration.total_seconds(), min(request.max_points, GRID_POINTS))
    old = request.source is SourceChoice.ROLLUP or (horizon is not None and horizon > window.start)
    least = max(fits, GRID_LEAST_STEP_S, ROLLUP_BUCKET_SECONDS if old else 0)
    for step in LADDER_S:
        whole = TimeWindow(bucket_start(window.start, step), window.end)
        # The store takes its width from the cap, so only a step that the cap gives back counts.
        if step >= least and ladder_width(whole.duration.total_seconds(),
                                          _cap(whole, step)) == step:  # fmt: skip
            break
    # A page may send a grid's own start and end back, and its first step reaches back a little.
    if window.duration > BATCH_MAX_SPAN + timedelta(seconds=step):
        raise ValidationError("several graphs cover at most 7 days", field="range")
    fixed = replace(request, range=TimeRange(None, whole.start, whole.end),
                    max_points=_cap(whole, step), step_s=step, percentiles=False)  # fmt: skip
    return fixed, GridView(whole.start, whole.end, step, preset.value if preset else None)


class Taken(Protocol):
    """One step of a line that says when its readings were taken."""

    @property
    def first(self) -> datetime | None:
        """When the first reading was taken.

        Args:
            None

        Returns:
            datetime | None: ``None`` for a step without a reading.

        Raises:
            None
        """
        ...

    @property
    def last(self) -> datetime | None:
        """When the last reading was taken.

        Args:
            None

        Returns:
            datetime | None: ``None`` for a step without a reading.

        Raises:
            None
        """
        ...


def without_false_gaps[T: Taken](
    points: Sequence[T], window: TimeWindow, every: PollIntervals
) -> list[T]:
    """Leave out the empty steps in which no poll was due.

    The times of the samples decide, by the rule of a graph of single samples: a poll is
    missing where two of them are more than ``GAP_FACTOR`` intervals apart (E.19). The steps
    alone cannot tell. With a step as long as the interval, one missing poll leaves one empty
    step, and so does a poll that came a second late, in the step after its own.

    Args:
        points: One point for each step, empty ones included.
        window: The window.
        every: The poll intervals in force.

    Returns:
        list[T]: The points; an empty one is left only where a poll is missing.

    Raises:
        None
    """
    out: list[T] = []
    empty: list[T] = []
    before = window.start
    for point in points:
        if point.first is None or point.last is None:
            empty.append(point)
            continue
        out.extend(empty if empty and every.missing(before, point.first) else ())
        out.append(point)
        empty, before = [], point.last
    return [*out, *(empty if every.missing(before, window.end) else ())]
