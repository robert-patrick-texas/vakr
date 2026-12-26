"""The two ends of a graph's window: an empty one is no gap until a sample is missing (E.19, E.72).

A window begins and ends at any second, and a bucket at a round time. So the first or
the last bucket may be empty although no poll was missed. How long an end may be empty
depends on the tier there. Native samples come with each poll. Where they have expired,
only rollups that lie whole in the window count, so a part of one quarter-hour may show
nothing.

Dependencies:
    vakr.domain.series: Series, their spans, and the times of their samples.
    vakr.query.history_limits: The factor of E.19 and the width of a rollup.

Safety:
    Pure; an outage at either end keeps its ``None`` points.

Example:
    >>> ROLLUP_CUT.total_seconds()
    900.0
"""

from datetime import timedelta

from vakr.domain.enums import SeriesSource
from vakr.domain.series import Series, SeriesPoint
from vakr.query.history_limits import GAP_FACTOR, ROLLUP_CUT


def quiet_ends(series: Series, interval: timedelta) -> tuple[timedelta, timedelta]:
    """Tell how long each end of a window may be empty before a sample is missing (E.19).

    Args:
        series: The series as it was read.
        interval: The effective poll interval.

    Returns:
        tuple[timedelta, timedelta]: For the start and for the end.

    Raises:
        None
    """
    first, last = series.resolutions[0].source, series.resolutions[-1].source
    head, tail = (ROLLUP_CUT if source is SeriesSource.ROLLUP else GAP_FACTOR * interval
                  for source in (first, last))  # fmt: skip
    return head, tail


def without_edges(series: Series, interval: timedelta) -> list[SeriesPoint]:
    """Leave out the empty buckets at the window's ends that no sample is missing from (E.19).

    A bucket begins at a round time and a poll does not. So the newest bucket is empty until the
    next poll is stored, and the oldest one is when the window begins right after a poll. The
    times of the samples tell this from an outage, as they do in a native series.

    Args:
        series: A bucketed series.
        interval: The effective poll interval.

    Returns:
        list[SeriesPoint]: The points; an outage at either end keeps its ``None`` points.

    Raises:
        None
    """
    points, window = list(series.points), series.window
    first, last = series.first_sample_at, series.last_sample_at
    head, tail = quiet_ends(series, interval)
    if first is None or last is None:
        return points
    if window.end - last <= tail:
        points = [p for p in points if p.timestamp <= last]
    if first - window.start <= head:
        # The bucket that holds the first sample is the last one that begins at or before it.
        empty = sum(p.timestamp <= first for p in points) - 1
        points = points[max(empty, 0) :]
    return points
