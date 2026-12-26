"""The reads behind the averages of the quarter-hours stay few (E.72, 12.9, API-005).

The averages themselves are in ``tests/contract/contract_quarters.py``, for every store.

Dependencies:
    pytest; vakr.domain.quarters.

Example:
    $ uv run pytest tests/unit/domain/test_quarters.py
"""

from datetime import UTC, datetime, timedelta

from vakr.domain.downsampling import Cell
from vakr.domain.quarters import QUARTER_US, quarter_averages, whole_quarters
from vakr.domain.series import TimeWindow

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
    holes = {0, 1, 50, 1000, *range(2870, 2880)}
    rolled = {n: 1.0 for n in whole if n - whole.start not in holes}
    reads: list[tuple[int, int]] = []

    def read(bounds: tuple[int, int]) -> dict[int, Cell]:
        """Note a read that finds nothing.

        Args:
            bounds: What is asked for.

        Returns:
            dict[int, Cell]: No samples.

        Raises:
            None
        """
        reads.append((bounds[0] // QUARTER_US - whole.start, bounds[1] // QUARTER_US - whole.start))
        return {}

    found = quarter_averages(window, None, rolled, read)
    assert reads == [(0, 51), (1000, 1001), (2870, 2880)]
    assert len(found) == len(whole) - len(holes)
    reads.clear()
    assert quarter_averages(window, START + timedelta(days=20, minutes=1), rolled, read) == found
    assert reads == [(2870, 2880)]  # nothing is left before the horizon
    reads.clear()
    quarter_averages(window, None, dict.fromkeys(whole, 2.0), read)
    assert reads == []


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
