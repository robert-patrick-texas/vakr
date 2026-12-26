"""Quarter-hours: which of a window count, and the native samples of those without a rollup (E.72).

A rollup holds one quarter-hour, which starts at :00, :15, :30 or :45 UTC. Two readers
rest on them. A long graph takes its steps from them, and the 95th percentile of a
window takes the average of each. Both use these rules, so the average, the peak and
the 95th percentile of one answer rest on the same samples:

1. A rollup counts only when it lies whole in the window. Of one that the window cuts,
   nobody can say which samples lie inside.
2. A quarter-hour without a rollup has its native samples: the newest ones, which wait up
   to about 90 minutes for theirs (E.10), one whose rollup is late, and the two that the
   ends of the window cut.
3. Where the samples have expired too, nothing was measured. That is never zero.

A carrier takes one 95th percentile over a whole month, from averages of short, equal
times. vakr takes it from the averages of the whole quarter-hours, so the figure is the
same on every range, for all 400 days. The stored p95 of each quarter-hour is no help:
those of different buckets cannot be combined (E.28 decision 9).

Dependencies:
    vakr.domain.downsampling, rollups, series, timestamps: Buckets, widths, and windows.

Safety:
    Pure. Native samples are read once for each run of quarter-hours without a rollup, and
    runs less than a day apart are one run, so there is at most one read for each day.

Example:
    >>> from datetime import UTC, datetime
    >>> w = TimeWindow(datetime(2026, 1, 1, 0, 5, tzinfo=UTC), datetime(2026, 1, 1, 1, tzinfo=UTC))
    >>> len(whole_quarters(w)), whole_quarters(w).start % 96
    (3, 1)
"""

from collections.abc import Callable, Iterable, Mapping

from vakr.domain.downsampling import Cell
from vakr.domain.rollups import ROLLUP_BUCKET_SECONDS
from vakr.domain.series import TimeWindow
from vakr.domain.timestamps import to_epoch_us

QUARTER_US = ROLLUP_BUCKET_SECONDS * 1_000_000
_DAY = 96  # quarter-hours

type Bounds = tuple[int, int]
"""Start, and end (exclusive), in epoch microseconds."""
type Quarters = tuple[tuple[int, float], ...]
"""``(number, average)`` of each measured quarter-hour, oldest first; its number is its start in
quarter-hours since the epoch."""


def whole_quarters(window: TimeWindow) -> range:
    """Return the numbers of the quarter-hours that lie whole in a window.

    Args:
        window: The window.

    Returns:
        range: Quarter-hours since the epoch; empty for a window that holds none.

    Raises:
        None
    """
    first = -(-to_epoch_us(window.start) // QUARTER_US)
    return range(first, max(first, to_epoch_us(window.end) // QUARTER_US))


def _runs(numbers: Iterable[int]) -> list[tuple[int, int]]:
    """Join numbers that stand less than a day apart into runs.

    Args:
        numbers: Quarter-hours, ascending.

    Returns:
        list[tuple[int, int]]: The first number of each run, and the one after its last.

    Raises:
        None
    """
    runs: list[tuple[int, int]] = []
    for n in numbers:
        if runs and n - runs[-1][1] < _DAY:
            runs[-1] = (runs[-1][0], n + 1)
        else:
            runs.append((n, n + 1))
    return runs


def sampled_quarters(
    numbers: Iterable[int], bounds: Bounds, read: Callable[[Bounds, int], Mapping[int, Cell]]
) -> dict[int, Cell]:
    """Fold the native samples of some quarter-hours, one bucket for each.

    Args:
        numbers: The quarter-hours, those without a rollup.
        bounds: The window; no sample outside it counts.
        read: Folds the native samples of a stretch into buckets of a width in seconds.

    Returns:
        dict[int, Cell]: The quarter-hours with a sample, and no other.

    Raises:
        None
    """
    wanted = set(numbers)
    found: dict[int, Cell] = {}
    for start, stop in _runs(sorted(wanted)):
        stretch = (max(start * QUARTER_US, bounds[0]), min(stop * QUARTER_US, bounds[1]))
        # A run may hold quarter-hours that have a rollup: their samples are in it already.
        cells = read(stretch, ROLLUP_BUCKET_SECONDS)
        found |= {n: cell for n, cell in cells.items() if n in wanted}
    return found


def quarter_averages(
    window: TimeWindow, rolled: Mapping[int, float | None], sampled: Mapping[int, Cell]
) -> Quarters:
    """Return the average of every whole quarter-hour of a window that was measured.

    Args:
        window: The window.
        rolled: The mean of each stored rollup by quarter-hour; ``None`` for a rollup that
            holds no valid sample.
        sampled: The native samples of quarter-hours without a rollup.

    Returns:
        Quarters: Each quarter-hour once, oldest first.

    Raises:
        None
    """
    means = {n: cell.mean for n, cell in sampled.items()} | dict(rolled)
    whole = whole_quarters(window)
    return tuple((n, mean) for n, mean in sorted(means.items()) if mean is not None and n in whole)
