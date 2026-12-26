"""The reads behind the averages of the quarter-hours stay few (E.72, 12.9, API-005).

The averages themselves are in ``tests/contract/contract_quarters.py``, for every store.

Dependencies:
    pytest; vakr.domain.quarters.

Example:
    $ uv run pytest tests/unit/domain/test_quarters.py
"""

from datetime import UTC, datetime, timedelta

from vakr.domain.downsampling import Cell
from vakr.domain.quarters import (
    QUARTER_US,
    Bounds,
    quarter_averages,
    sampled_quarters,
    whole_quarters,
)
from vakr.domain.rollups import ROLLUP_BUCKET_SECONDS
from vakr.domain.series import TimeWindow
from vakr.domain.timestamps import to_epoch_us

START = datetime(2026, 10, 1, tzinfo=UTC)


def test_e72_one_read_for_each_run_of_quarter_hours_without_a_rollup() -> None:
    """E.72, 12.9: holes less than a day apart are one read, and what has a rollup is not read.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    window = TimeWindow(START, START + timedelta(days=30))
    whole = whole_quarters(window)
    assert len(whole) == 30 * 96
    first, reads = whole.start, list[tuple[int, int]]()
    holes = [first + n for n in (0, 1, 50, 1000, *range(2870, 2880))]

    def read(bounds: Bounds, width: int) -> dict[int, Cell]:
        """Note a read, and find one sample of 5.0 in each quarter-hour that it covers.

        Args:
            bounds: What is asked for.
            width: Seconds of a bucket.

        Returns:
            dict[int, Cell]: One bucket for each quarter-hour.

        Raises:
            None
        """
        assert width == ROLLUP_BUCKET_SECONDS
        start, stop = bounds[0] // QUARTER_US, bounds[1] // QUARTER_US
        reads.append((start - first, stop - first))
        return {n: Cell(1, 1, 5.0, 5.0, 5.0) for n in range(start, stop)}

    ends = (to_epoch_us(window.start), to_epoch_us(window.end))
    found = sampled_quarters(holes, ends, read)
    assert reads == [(0, 51), (1000, 1001), (2870, 2880)]
    assert sorted(found) == holes  # what lies between two holes has a rollup, and is left out
    reads.clear()
    assert sampled_quarters([], ends, read) == {}
    assert reads == []


def test_e72_a_stored_rollup_wins_over_the_samples_of_its_quarter_hour() -> None:
    """E.72 #8: the samples that a longer read finds never replace a rollup's mean.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    window = TimeWindow(START, START + timedelta(hours=1))
    first = whole_quarters(window).start
    sampled = {first + n: Cell(1, 1, 5.0, 5.0, 5.0) for n in range(3)}
    averages = quarter_averages(window, {first + 1: 2.0, first + 2: None}, sampled)
    assert averages == ((first, 5.0), (first + 1, 2.0))


def test_e72_a_window_without_a_whole_quarter_hour_has_none() -> None:
    """E.72: a window inside one quarter-hour, or across one edge, holds no whole one.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    for start, end in ((1, 14), (10, 29), (1, 15)):
        window = TimeWindow(START + timedelta(minutes=start), START + timedelta(minutes=end))
        assert len(whole_quarters(window)) == 0
    assert len(whole_quarters(TimeWindow(START, START + timedelta(minutes=15)))) == 1
