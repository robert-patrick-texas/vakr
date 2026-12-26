"""The average of each whole quarter-hour of a window, for one 95th percentile (10.6, E.72).

A carrier takes one 95th percentile over a whole month, from averages of short,
equal times. vakr takes it from the averages of the quarter-hours, which start at
:00, :15, :30 and :45 UTC. That is the width of its rollups, so the figure is the
same on every range, for all 400 days. The stored p95 of each quarter-hour is no
help: those of different buckets cannot be combined (E.28 decision 9).

Each quarter-hour counts at most once, by its number since the epoch:

1. Its stored rollup gives the average, wherever one is stored.
2. A quarter-hour without a rollup has the mean of its valid native samples. The
   newest ones wait up to about 90 minutes for their rollup (E.10), and one whose
   rollup is late waits longer.
3. Only whole quarter-hours count: the window's two ends cut a part off at most two.
4. One without a valid sample is left out. It is never zero.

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
from datetime import datetime

from vakr.domain.downsampling import Cell
from vakr.domain.rollups import ROLLUP_BUCKET_SECONDS
from vakr.domain.series import TimeWindow
from vakr.domain.timestamps import to_epoch_us

QUARTER_US = ROLLUP_BUCKET_SECONDS * 1_000_000
_DAY = 96  # quarter-hours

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


def quarter_averages(
    window: TimeWindow, horizon: datetime | None, rolled: Mapping[int, float | None],
    read: Callable[[tuple[int, int]], Mapping[int, Cell]],
) -> Quarters:  # fmt: skip
    """Return the average of every whole quarter-hour of a window that was measured.

    Args:
        window: The window.
        horizon: Time before which native samples have expired, or ``None``.
        rolled: The mean of each stored rollup by quarter-hour; ``None`` for a rollup that
            holds no valid sample.
        read: Folds the native samples of ``[start_us, end_us)`` into quarter-hours.

    Returns:
        Quarters: Each quarter-hour once, oldest first.

    Raises:
        None
    """
    whole = whole_quarters(window)
    found = {n: mean for n, mean in rolled.items() if mean is not None and n in whole}
    # A quarter-hour that the horizon cuts has lost a part of its samples.
    first = whole.start if horizon is None else -(-to_epoch_us(horizon) // QUARTER_US)
    waiting = (n for n in range(max(first, whole.start), whole.stop) if n not in rolled)
    for start, stop in _runs(waiting):
        for n, cell in read((start * QUARTER_US, stop * QUARTER_US)).items():
            if n not in rolled and cell.mean is not None:
                found[n] = cell.mean
    return tuple(sorted(found.items()))
