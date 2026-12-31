"""Where the line of a series breaks: a gap where a poll is missing, and only there (E.19, E.82 #6).

A series comes in one of three forms, and each has its own trap. Single samples have no
point where one is missing. Buckets of a graph of its own have an empty one at each end
that is no gap. The steps of a shared grid, and buckets that are shorter than an older poll
interval, are empty between two polls that both came. The poll intervals in force decide.

Dependencies:
    vakr.query.history_ends, history_grid, history_markers: The rule for each form.
    vakr.query.poll_intervals: Which interval was in force when.

Safety:
    Pure; never invents a value, only ``None`` gaps.

Example:
    >>> with_gaps.__name__
    'with_gaps'
"""

from collections.abc import Callable, Sequence

from vakr.domain.enums import SeriesSource
from vakr.domain.series import Series, SeriesPoint
from vakr.query.history_ends import quiet_ends, without_edges
from vakr.query.history_grid import without_false_gaps
from vakr.query.history_markers import insert_gaps
from vakr.query.poll_intervals import PollIntervals


def _judged(series: Series, every: PollIntervals, *, raw: bool) -> list[SeriesPoint]:
    """Show a gap where a poll is missing, and only there.

    The rollup span of a raw series already holds a point for every bucket, gaps included.

    Args:
        series: The series as it was read.
        every: The effective poll intervals.
        raw: One point for each sample in the native span, rather than buckets.

    Returns:
        list[SeriesPoint]: The points, in time order.

    Raises:
        None
    """
    if not raw:
        return without_false_gaps(without_edges(series, every), series.window, every)
    out: list[SeriesPoint] = []
    for span in series.resolutions:
        inside = [p for p in series.points if span.start <= p.timestamp < span.end]
        native = span.source is SeriesSource.NATIVE and span.bucket_seconds is None
        out.extend(insert_gaps(inside, every)[0] if native else inside)
    return out


def _paused(
    series: Series, points: Sequence[SeriesPoint], newest: PollIntervals, *, raw: bool
) -> bool:
    """Tell whether the newest interval sees a pause in a series.

    Args:
        series: The series as it was read.
        points: Its points, judged by the newest interval.
        newest: The newest effective poll interval.
        raw: One point for each sample, rather than buckets.

    Returns:
        bool: True for a gap between two points, and for an end without a sample: single samples
        have no point there.

    Raises:
        None
    """
    # A sample without a value is no pause: it has a flag, or its step says when it was taken.
    if any(p.value is None and p.first is None and not p.quality for p in points):
        return True
    if not raw or not points:
        return False
    head, tail = quiet_ends(series, newest)
    first, last = points[0].timestamp, points[-1].timestamp
    return first - series.window.start > head or series.window.end - last > tail


def with_gaps(
    series: Series, newest_s: float, intervals: Callable[[], PollIntervals], *, raw: bool
) -> tuple[list[SeriesPoint], PollIntervals]:
    """Judge a series by the newest interval, and where that sees a gap, by those in force then.

    Args:
        series: The series as it was read.
        newest_s: The newest effective poll interval, in seconds.
        intervals: Reads the intervals of the window; not asked for a series without a gap.
        raw: One point for each sample, rather than buckets.

    Returns:
        tuple[list[SeriesPoint], PollIntervals]: The points, in time order, and the intervals
        that judged them.

    Raises:
        StorageError: If the store cannot be read.
    """
    newest = PollIntervals(newest_s)
    points = _judged(series, newest, raw=raw)
    if not _paused(series, points, newest, raw=raw) or (every := intervals()) == newest:
        return points, newest
    return _judged(series, every, raw=raw), every
