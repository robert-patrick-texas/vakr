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
    >>> found = percentile([(first + n, float(n)) for n in range(40)], day, day.end, 2.0)
    >>> found.value, found.measured, found.quarter_hours
    (74.0, 40, 96)
"""

from collections.abc import Sequence
from datetime import datetime

from vakr.domain.quarters import whole_quarters
from vakr.domain.series import TimeWindow
from vakr.logic.stats import p95, p95_is_maximum
from vakr.query.history_views import PercentileView, ReferenceView, SeriesView
from vakr.query.units import si_text

LEAST = next(n for n in range(1, 100) if not p95_is_maximum(n))
"""Fewest measured quarter-hours with a 95th percentile: 20, which are 5 hours (E.72)."""


def percentile(
    quarters: Sequence[tuple[int, float]], window: TimeWindow, until: datetime, scale: float
) -> PercentileView:
    """Return the 95th percentile of a window from the averages of its quarter-hours.

    Args:
        quarters: Number and average of each measured quarter-hour.
        window: The window.
        until: The present. A range may end up to 5 minutes from now (E.28), and a
            quarter-hour that still runs has no average yet.
        scale: Factor applied to the averages, such as ``100 / capacity``.

    Returns:
        PercentileView: The figure, or why there is none, with the quarter-hours it rests on.

    Raises:
        None
    """
    ended = until < window.end
    whole = whole_quarters(window if not ended else TimeWindow(window.start, until))
    averages = [average for number, average in quarters if number in whole]
    if len(averages) >= LEAST:
        return PercentileView(p95(averages) * scale, len(averages), len(whole), None)
    reason = (
        f"the 95th percentile needs {LEAST} measured quarter-hours (5 hours), and this window "
        f"has {len(averages) or 'none'}"
    )
    return PercentileView(None, len(averages), len(whole), reason)


def percentile_lines(series: Sequence[SeriesView], base: str) -> tuple[ReferenceView, ...]:
    """Return a level line for each series that has a 95th percentile.

    Args:
        series: The series of one graph.
        base: The graph's base unit, such as ``bit/s``.

    Returns:
        tuple[ReferenceView, ...]: One line for each figure, in the order of the series.

    Raises:
        None
    """
    several = len({s.position for s in series}) > 1
    lines = []
    for s in series:
        if s.p95 is None or s.p95.value is None:
            continue
        way = "in" if s.metric.startswith("in_") else "out"
        where = f" ({s.position})" if several else ""
        label = f"95th percentile {way}{where}: {si_text(s.p95.value, base)}"
        lines.append(ReferenceView(f"p95_{way}", s.p95.value, label))
    return tuple(lines)
