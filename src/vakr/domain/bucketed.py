"""One bucketed series from both tiers: rollups as far as they reach, then samples (10.6, E.72).

A store reads one series of one collector in two ways, ``TierReads``. This module says
what to read and joins it, so that every store gives the same series (DB-004, DB-006):

- a rollup span takes the rollups that lie whole in the window, and the native samples of
  each quarter-hour in the span that has none (``vakr.domain.quarters``);
- a native span takes native samples alone;
- where a native span follows a rollup span in steps of the same width, a step that holds
  both parts is one step: its average weighs the samples of both, and its lowest and
  highest value are those of both;
- the series keeps the times of its first and its last sample, which a bucket's start does
  not tell. A reader needs them to know an outage from a bucket in which no poll was due
  yet (E.19).

Dependencies:
    vakr.domain.downsampling, quarters: Widths, buckets, and which quarter-hours to read.

Safety:
    Pure; the reads are the store's, each bounded by the window.

Example:
    >>> from datetime import UTC, datetime
    >>> from vakr.domain.downsampling import downsample_spans
    >>> from vakr.domain.ids import InterfaceId, new_id
    >>> w = TimeWindow(datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 1, 1, 0, 2, tzinfo=UTC))
    >>> reads = TierReads(lambda bounds, width: {}, lambda bounds, width, rolled: {})
    >>> which = (new_id(InterfaceId), CollectorId(new_id(CollectorId)), Metric.IN_BPS)
    >>> spans = downsample_spans(w, None, rollups=False, source=None)
    >>> [p.value for p in downsampled(which, w, 10, spans, None, reads).points]
    [None, None]
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from vakr.domain.downsampling import Cell, bucket_points, ladder_width
from vakr.domain.enums import SeriesSource
from vakr.domain.ids import CollectorId
from vakr.domain.quarters import (
    QUARTER_US,
    Bounds,
    quarter_averages,
    sampled_quarters,
    whole_quarters,
)
from vakr.domain.rollups import ROLLUP_BUCKET_SECONDS
from vakr.domain.series import Metric, Series, SeriesPoint, SeriesResolution, TimeWindow
from vakr.domain.timestamps import from_epoch_us, to_epoch_us


@dataclass(frozen=True, slots=True)
class TierReads:
    """How a store reads one series of one collector.

    Attributes:
        native: Folds the native samples of a stretch into buckets of a width in seconds.
        rollups: Does so with the 15-minute rollups that begin in a stretch, and notes the
            mean of each by its quarter-hour (``None`` for one without a valid sample).
            A store without rollups finds none.
    """

    native: Callable[[Bounds, int], Mapping[int, Cell]]
    rollups: Callable[[Bounds, int, dict[int, float | None]], Mapping[int, Cell]]


@dataclass(slots=True)
class _Stretch:
    """Steps of one width that follow each other.

    Attributes:
        bounds: From where to where.
        width: Seconds of a step.
        cells: The steps that hold a sample.
    """

    bounds: Bounds
    width: int
    cells: dict[int, Cell]

    def take(self, cells: Mapping[int, Cell], width: int) -> None:
        """Fold buckets in that are as wide as a step, or narrower.

        Args:
            cells: The buckets, by their number since the epoch.
            width: Seconds of each.

        Returns:
            None

        Raises:
            None
        """
        for number, cell in cells.items():
            self.cells.setdefault(number * width // self.width, Cell()).join(cell)


def _joined(stretches: Sequence[_Stretch]) -> list[_Stretch]:
    """Join stretches of one width that follow each other, so that a step they share is one step.

    Args:
        stretches: The spans as they were read, oldest first.

    Returns:
        list[_Stretch]: One stretch for each change of the width.

    Raises:
        None
    """
    out: list[_Stretch] = []
    for part in stretches:
        if out and out[-1].width == part.width:
            out[-1].bounds = (out[-1].bounds[0], part.bounds[1])
            out[-1].take(part.cells, part.width)
        else:
            out.append(part)
    return out


def _sample_times(stretches: Sequence[_Stretch], end: datetime) -> list[datetime | None]:
    """Return the times of the oldest sample, of the newest one, and of the newest with a value.

    Args:
        stretches: What was read.
        end: The end of the window: a rollup counts to its own end, which may be later.

    Returns:
        list[datetime | None]: The three times; ``None`` without such a sample.

    Raises:
        None
    """
    cells = [c for part in stretches for c in part.cells.values()]
    found = (min((c.first for c in cells if c.first is not None), default=None),
             max((c.last for c in cells if c.last is not None), default=None),
             max((c.valued for c in cells if c.valued is not None), default=None))  # fmt: skip
    return [None if us is None else min(from_epoch_us(us), end) for us in found]


def _read_spans(
    window: TimeWindow, spans: Sequence[SeriesResolution], width: int, reads: TierReads,
    rolled: dict[int, float | None], *, quarters: bool,
) -> list[_Stretch]:  # fmt: skip
    """Read each span from its own tier.

    Args:
        window: The window.
        spans: The spans, oldest first.
        width: The ladder width of the window.
        reads: The store's reads.
        rolled: Receives the mean of each rollup that lies whole in the window.
        quarters: Note the rollups beside the native spans too.

    Returns:
        list[_Stretch]: One for each span.

    Raises:
        None
    """
    inside = whole_quarters(window)
    parts: list[_Stretch] = []
    for span in spans:
        bounds = (to_epoch_us(span.start), to_epoch_us(span.end))
        part = _Stretch(bounds, max(width, span.bucket_seconds or 0), {})
        rollup = span.source is SeriesSource.ROLLUP
        if rollup or quarters:
            whole = (max(bounds[0], inside.start * QUARTER_US),
                     min(bounds[1], inside.stop * QUARTER_US))  # fmt: skip
            part.cells = dict(reads.rollups(whole, part.width, rolled))
        if not rollup:
            part.cells = dict(reads.native(bounds, part.width))
        parts.append(part)
    return parts


def _touched(bounds: Bounds) -> range:
    """Return the numbers of the quarter-hours that a stretch holds a part of.

    Args:
        bounds: The stretch.

    Returns:
        range: Quarter-hours since the epoch.

    Raises:
        None
    """
    return range(bounds[0] // QUARTER_US, -(-bounds[1] // QUARTER_US))


def downsampled(
    which: tuple[UUID, CollectorId, Metric], window: TimeWindow, max_points: int,
    spans: Sequence[SeriesResolution], horizon: datetime | None, reads: TierReads, *,
    quarters: bool = False,
) -> Series:  # fmt: skip
    """Read every span into buckets and join them into one series.

    Args:
        which: Interface or device, collector, and metric.
        window: The window.
        max_points: Point cap.
        spans: What ``downsample_spans`` returned for the window.
        horizon: Time before which native samples have expired, or ``None``.
        reads: The store's reads.
        quarters: Also give the averages of the whole quarter-hours.

    Returns:
        Series: Points per bucket, spans with their widths, truncation, and sample times.

    Raises:
        None
    """
    rolled: dict[int, float | None] = {}
    width = ladder_width(window.duration.total_seconds(), max_points)
    parts = _read_spans(window, spans, width, reads, rolled, quarters=quarters)
    both = list(zip(spans, parts, strict=True))
    long = [(p, _touched(p.bounds)) for s, p in both if s.source is SeriesSource.ROLLUP]
    wanted = set(whole_quarters(window) if quarters else ()).union(*(held for _, held in long))
    kept = 0 if horizon is None else to_epoch_us(horizon)
    missing = (n for n in wanted if n not in rolled and n * QUARTER_US >= kept)
    ends = (to_epoch_us(window.start), to_epoch_us(window.end))
    sampled = sampled_quarters(missing, ends, reads.native)
    for part, held in long:
        part.take({n: c for n, c in sampled.items() if n in held}, ROLLUP_BUCKET_SECONDS)
    shown = tuple(SeriesResolution(s.source, s.start, s.end, p.width) for s, p in both)
    points: list[SeriesPoint] = []
    for part in (joined := _joined(parts)):
        room = max_points + 1 - len(points)
        points.extend(bucket_points(part.cells, part.bounds, part.width, room))
    times = _sample_times(joined, window.end)
    averages = quarter_averages(window, rolled, sampled) if quarters else None
    return Series(*which, window, tuple(points[:max_points]), shown, len(points) > max_points,
                  times[0], times[1], times[2], averages)  # fmt: skip
