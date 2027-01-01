"""Downsampling on the fixed width ladder: widths, spans, and bucket points (10.6, E.19, E.21).

A graph of seven or thirty days has more samples than the 1,200-point cap
(10.6), so the server buckets them. Every backend buckets the same way, so
a memory store and a SQLite store return equal series (DB-004, DB-006):

1. ``ladder_width`` picks the narrowest width on ``LADDER_S`` (60 s to one
   day) that keeps the whole window within the point cap.
2. ``downsample_spans`` splits the window at the native horizon, as
   ``resolution_spans`` does, or takes the source that the caller names (the
   10.6 table's "rollup" ranges, or an explicit "native" request). Rollups
   use at least the 15-minute width. They end with the newest one that is
   stored, and native samples follow in the same steps (E.72).
3. Each output bucket is UTC-aligned (``epoch_us // width``) and folds its
   inputs into a ``Cell``: sample and valid counts, minimum, maximum, sum,
   the union of quality flags, and when the first and the last sample were
   taken. Rollup buckets fold in with their own counts, ``mean x valid_count``
   as the sum, their minimum and maximum, and their start as the time.
4. ``bucket_points`` emits one point per bucket of a span, ``None`` where no
   valid value exists (STORE-012), with the min/max envelope so peaks
   survive (10.6). The first point sits at the span start when its bucket
   begins earlier.
5. ``vakr.domain.bucketed.downsampled`` reads the spans by these rules and
   joins them into the series.

Dependencies:
    vakr.domain.series, series_assembly, rollups: Read models and spans.

Safety:
    Pure; a bucket without a valid value is a gap, never zero.

Example:
    >>> ladder_width(86_400, 1200), ladder_width(30 * 86_400, 1200)
    (120, 3600)
    >>> c = Cell()
    >>> c.add(2, 2, 1.0, 3.0, 4.0, 0, (5, 35, 35))
    >>> [p.value for p in bucket_points({0: c}, (0, 120_000_000), 60, 10)]
    [2.0, None]
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from vakr.domain.enums import SeriesSource
from vakr.domain.errors import ValidationError
from vakr.domain.quality import Quality
from vakr.domain.rollups import ROLLUP_BUCKET_SECONDS, bucket_start
from vakr.domain.series import SeriesPoint, SeriesResolution, TimeWindow
from vakr.domain.series_assembly import resolution_spans
from vakr.domain.timestamps import from_epoch_us

LADDER_S = (60, 120, 300, 600, 900, 1800, 3600, 7200, 10800, 14400, 21600, 28800, 43200, 86400)
"""Downsampling bucket widths in seconds, narrowest first (ADR-021, E.21)."""

_US = 1_000_000


def cap_for(duration_s: float, step: int) -> int:
    """Return the fewest points that hold a window in steps of one width.

    Two points are reserved for the partial buckets at the window's ends
    and at a native/rollup boundary.

    ``ladder_width`` of this cap is the step, or a finer one where the window is too short for it.

    Args:
        duration_s: Window length in seconds.
        step: Seconds of a step.

    Returns:
        int: The points.

    Raises:
        None
    """
    return int(-(-duration_s // step)) + 2


def ladder_width(duration_s: float, max_points: int) -> int:
    """Return the narrowest ladder width keeping a window within ``max_points`` (``cap_for``).

    Args:
        duration_s: Window length in seconds.
        max_points: Point cap.

    Returns:
        int: Bucket width in seconds; the widest rung if none fits.

    Raises:
        None
    """
    return next((w for w in LADDER_S if cap_for(duration_s, w) <= max_points), LADDER_S[-1])


def downsample_spans(
    window: TimeWindow, horizon: datetime | None, *, rollups: bool, source: SeriesSource | None,
    covered: datetime | None = None,
) -> tuple[SeriesResolution, ...]:  # fmt: skip
    """Return the spans a downsampled read covers, oldest first.

    Args:
        window: The requested window.
        horizon: Time before which native data has expired, or ``None``.
        rollups: Whether the backend keeps rollups.
        source: ``None`` to split at the horizon, else ``NATIVE`` for the whole
            window, or ``ROLLUP`` for as much of it as rollups cover.
        covered: End of the newest stored rollup, for ``ROLLUP``; ``None`` without one.

    Returns:
        tuple[SeriesResolution, ...]: Spans tiling the window. A width is the least one of the
        span; the reader fills in the one it used.

    Raises:
        ValidationError: If ``ROLLUP`` is forced on a backend without rollups.
    """
    if source is None:
        return resolution_spans(window, horizon, rollups=rollups)
    if source is SeriesSource.ROLLUP and not rollups:
        raise ValidationError("this telemetry store keeps no rollups", field="source")
    if source is SeriesSource.NATIVE:
        return (SeriesResolution(source, window.start, window.end),)
    # Only whole rollups count, so samples have the part of a quarter-hour that the end cuts.
    cut = window.start if covered is None else min(covered, bucket_start(window.end))
    if horizon is not None:
        cut = max(cut, min(horizon, window.end))  # no sample is left before it
    parts = ((source, window.start, cut), (SeriesSource.NATIVE, max(cut, window.start), window.end))
    return tuple(SeriesResolution(tier, start, end, ROLLUP_BUCKET_SECONDS)
                 for tier, start, end in parts if start < end)  # fmt: skip


@dataclass(slots=True)
class Cell:
    """One output bucket while partial aggregates are folded into it.

    Attributes:
        count: Samples (or rollup samples) seen.
        valid: Samples with a value.
        low: Smallest value, once ``valid > 0``.
        high: Largest value, once ``valid > 0``.
        total: Sum of values (rollups: mean times valid count).
        quality: Union of quality flags.
        first: Time of the oldest sample, in epoch microseconds.
        last: Time of the newest sample.
        valued: Time of the newest sample with a value.
    """

    count: int = 0
    valid: int = 0
    low: float | None = None
    high: float | None = None
    total: float = 0.0
    quality: int = 0
    first: int | None = None
    last: int | None = None
    valued: int | None = None

    @property
    def mean(self) -> float | None:
        """Return the mean of the values, which rounding never takes past the lowest or highest.

        Args:
            None

        Returns:
            float | None: ``None`` without a valid sample.

        Raises:
            None
        """
        if not self.valid or self.low is None or self.high is None:
            return None
        return min(max(self.total / self.valid, self.low), self.high)

    def add(
        self, count: int, valid: int, low: float | None, high: float | None, total: float,
        quality: int, times: tuple[int, int, int | None] | None = None,
    ) -> None:  # fmt: skip
        """Fold one partial aggregate in.

        Args:
            count: Its samples.
            valid: Its samples with a value.
            low: Its minimum, or ``None`` when ``valid`` is 0.
            high: Its maximum, or ``None`` when ``valid`` is 0.
            total: Its sum.
            quality: Its quality flags.
            times: When its oldest and newest sample were taken, and the newest one with a
                value (epoch microseconds).

        Returns:
            None

        Raises:
            None
        """
        self.count += count
        if valid and low is not None and high is not None:
            self.low = low if self.low is None else min(self.low, low)
            self.high = high if self.high is None else max(self.high, high)
            self.valid += valid
            self.total += total
        self.quality |= quality
        if times is not None:
            first, last, valued = times
            self.first = first if self.first is None else min(self.first, first)
            self.last = last if self.last is None else max(self.last, last)
            if valued is not None:
                self.valued = valued if self.valued is None else max(self.valued, valued)

    def join(self, other: Cell) -> None:
        """Fold another bucket in: a step that holds both has the samples of both.

        Args:
            other: The other bucket; it stays as it is.

        Returns:
            None

        Raises:
            None
        """
        times = (None if other.first is None or other.last is None
                 else (other.first, other.last, other.valued))  # fmt: skip
        self.add(other.count, other.valid, other.low, other.high, other.total, other.quality, times)


def slot_times(start_us: int, valid: int) -> tuple[int, int, int | None]:
    """Return what a 15-minute rollup says of the times of its samples.

    It keeps none of them, so it counts as reaching to its end.

    Args:
        start_us: The rollup's start.
        valid: Its samples with a value.

    Returns:
        tuple[int, int, int | None]: As ``Cell.add`` takes them.

    Raises:
        None
    """
    end = start_us + ROLLUP_BUCKET_SECONDS * _US
    return start_us, end - 1, end if valid else None


def bucket_points(
    cells: Mapping[int, Cell], bounds: tuple[int, int], width: int, room: int
) -> list[SeriesPoint]:
    """Emit one point per bucket of a span, gaps as ``None``, at most ``room`` of them.

    Args:
        cells: Folded buckets by index (``epoch_us // (width * 1e6)``).
        bounds: ``(start_us, end_us)`` of the span.
        width: Bucket width in seconds.
        room: Most points to emit; the caller truncates past its cap.

    Returns:
        list[SeriesPoint]: Points in time order; the first bucket's point sits
        at the span start when the bucket begins before it.

    Raises:
        None
    """
    w = width * _US
    out = []
    first = bounds[0] // w
    for bucket in range(first, min(-(-bounds[1] // w), first + max(room, 0))):
        at = from_epoch_us(max(bucket * w, bounds[0]))
        cell = cells.get(bucket, Cell())
        first, last = (None if us is None else from_epoch_us(us)
                       for us in (cell.first, cell.last))  # fmt: skip
        out.append(SeriesPoint(at, cell.mean, Quality(cell.quality), cell.low, cell.high,
                               first, last, cell.valid))  # fmt: skip
    return out
