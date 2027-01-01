"""One 95th percentile for the whole window of a traffic graph, and its line (12.6, RATE-008, E.72).

A carrier often bills for a circuit by the 95th percentile of a month. vakr gives one
figure for each direction and each collector: the nearest-rank p95 of the averages of the
quarter-hours in the window (``vakr.domain.quarters``). The definition is the same on
every range. Collectors are never merged (MPOS-008).

Below 20 measured quarter-hours the nearest-rank p95 is only the largest average, so there
is no figure, and the answer says why. It also says how many quarter-hours the window has
and how many were measured, so nobody takes a figure from half a window for the whole.

Dependencies:
    vakr.domain.quarters, series: Whole quarter-hours and their averages.
    vakr.logic.stats: The shared p95.
    vakr.query.history_views, units: Views and SI text.

Safety:
    Pure. A quarter-hour without a valid result is left out, never counted as zero.

Example:
    >>> from datetime import UTC, datetime
    >>> day = TimeWindow(datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 1, 2, tzinfo=UTC))
    >>> first = whole_quarters(day).start
    >>> ask = PercentileAsk(day.end, "bit/s")
    >>> found = percentile([(first + n, float(n)) for n in range(40)], day, ask, 60.0, 2.0)
    >>> found.value, found.text, found.measured, found.quarter_hours
    (74.0, '74 bit/s', 40, 96)
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from vakr.domain.quarters import QUARTER_US, whole_quarters
from vakr.domain.rollups import ROLLUP_BUCKET_SECONDS
from vakr.domain.series import TimeWindow
from vakr.domain.timestamps import to_epoch_us
from vakr.logic.stats import p95, p95_is_maximum
from vakr.query.history_views import PercentileView, ReferenceView, SeriesView
from vakr.query.units import si_text

LEAST = next(n for n in range(1, 100) if not p95_is_maximum(n))
"""Fewest measured quarter-hours with a 95th percentile: 20, which are 5 hours (E.72)."""


@dataclass(frozen=True, slots=True)
class PercentileAsk:
    """What a graph wants to know of its 95th percentile.

    Attributes:
        until: The present. A range may end up to 5 minutes from now (E.28), and a quarter-hour
            that still runs has no average yet.
        base: The graph's base unit, such as ``bit/s``.
    """

    until: datetime
    base: str


def percentile(
    quarters: Sequence[tuple[int, float]], window: TimeWindow, ask: PercentileAsk,
    interval_s: float, scale: float,
) -> PercentileView:  # fmt: skip
    """Return the 95th percentile of a window from the averages of its quarter-hours.

    A device that is polled less often than every 15 minutes has quarter-hours in which no
    poll was due. They are not missing. The stored averages do not tell which ones they are, so
    their number follows from the interval, and it may be one off.

    Args:
        quarters: Number and average of each measured quarter-hour.
        window: The window.
        ask: The present, and the unit.
        interval_s: The effective poll interval.
        scale: Factor applied to the averages, such as ``100 / capacity``.

    Returns:
        PercentileView: The figure, or why there is none, with the quarter-hours it rests on.

    Raises:
        None
    """
    whole = whole_quarters(window)
    ended = to_epoch_us(ask.until) // QUARTER_US
    whole = range(whole.start, max(whole.start, min(whole.stop, ended)))
    averages = [average for number, average in quarters if number in whole]
    seldom = interval_s > ROLLUP_BUCKET_SECONDS
    due = int(len(whole) * ROLLUP_BUCKET_SECONDS / interval_s) if seldom else len(whole)
    due = max(due, len(averages))
    if len(averages) >= LEAST:
        value = p95(averages) * scale
        return PercentileView(value, si_text(value, ask.base), len(averages), due, None)
    pace = f", with one poll every {interval_s / 60:.0f} minutes" if seldom else ""
    least = f"{LEAST} measured quarter-hours{'' if seldom else ' (5 hours)'}"
    has = f"{len(averages) or 'none'}{pace}"
    reason = f"the 95th percentile needs {least}, and this window has {has}"
    return PercentileView(None, None, len(averages), due, reason)


def percentile_lines(series: Sequence[SeriesView]) -> tuple[ReferenceView, ...]:
    """Return a level line for each series that has a 95th percentile.

    Args:
        series: The series of one graph, the newest part of each collector first.

    Returns:
        tuple[ReferenceView, ...]: One line for each figure, in the order of the series.

    Raises:
        None
    """
    several = len({s.position for s in series}) > 1
    lines, seen = [], set()
    for s in series:
        part = (s.collector_id, s.metric)
        earlier = ", earlier" if part in seen else ""  # it had the device twice (E.87 #4)
        seen.add(part)
        if s.p95 is None or s.p95.value is None:
            continue
        way = "in" if s.metric.startswith("in_") else "out"
        where = f" ({s.position}{earlier})" if several else ""
        label = f"95th percentile {way}{where}: {s.p95.text}"
        lines.append(ReferenceView(f"p95_{way}", s.p95.value, label))
    return tuple(lines)
