"""Latency against usual, and octets from counters (E.60 #1 to #5, #13, #14).

The owner's own examples are here: 1 to 3 ms across a metro line, and 33 ms that
become 38 ms across the WAN.

Dependencies:
    pytest; vakr.logic.usual, vakr.logic.volume.

Example:
    $ uv run pytest tests/unit/logic/test_logic_usual.py
"""

import pytest

from vakr.logic.usual import USUAL_HOURS, Move, is_shaky, judged, move_of, move_size, usual_of
from vakr.logic.volume import NARROW, WIDE, Tally

MS = 1_000


def said(now_ms: float | None, usual_ms: float | None, least_ms: float | None = None) -> str:
    """Judge a delay and name the verdict in one word.

    Args:
        now_ms: The delay now.
        usual_ms: The usual delay.
        least_ms: The smallest move that counts beside large ones.

    Returns:
        str: ``slower`` or ``faster``, with ``small`` before it for a small move, or ``usual``.

    Raises:
        None
    """
    move = move_of(None if now_ms is None else now_ms * MS,
                   None if usual_ms is None else usual_ms * MS,
                   None if least_ms is None else least_ms * MS)  # fmt: skip
    if move is None:
        return "usual"
    return ("" if move.large else "small ") + move.direction.value


@pytest.mark.parametrize(("now", "usual", "verdict"), [
    (5.0, 2.9, "usual"), (5.1, 2.9, "slower"), (5.1, 0.2, "slower"),  # under 3 ms: above 5 ms
    (4.9, 1.0, "usual"),
    (6.0, 3.0, "usual"), (6.1, 3.0, "slower"), (10.0, 5.0, "usual"), (10.1, 5.0, "slower"),
    (38.0, 33.0, "usual"), (66.0, 33.0, "usual"), (67.0, 33.0, "slower"),  # any other: double
    (16.5, 33.0, "faster"), (17.0, 33.0, "usual"), (5.0, 10.0, "faster"),  # half, from 10 ms up
    (4.0, 9.9, "usual"), (0.1, 9.9, "usual"),
    (None, 33.0, "usual"), (900.0, None, "usual"),  # nothing known, nothing far
])  # fmt: skip
def test_e60_3_large_moves(now: float | None, usual: float | None, verdict: str) -> None:
    """E.60 #2, #3: the owner's rule and its mirror, at each edge.

    Args:
        now: The delay now, in ms.
        usual: The usual delay, in ms.
        verdict: What follows.

    Returns:
        None

    Raises:
        None
    """
    assert said(now, usual) == verdict


def test_e60_4_a_smaller_move_counts_by_the_setting_alone() -> None:
    """E.60 #4: 33 ms to 38 ms shows with 5 ms, not with 10 ms; a large one stays large.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert [said(38, 33, least) for least in (None, 10, 5)] == ["usual", "usual", "small slower"]
    assert [said(28, 33, least) for least in (None, 10, 5)] == ["usual", "usual", "small faster"]
    assert [said(43, 33, least) for least in (None, 10, 5)] == ["usual", *["small slower"] * 2]
    assert said(90, 33, 5) == "slower"
    move = move_of(90 * MS, 30 * MS, None)
    assert move is not None
    assert (move.by_us, move.times) == (60 * MS, 3.0)
    flat = move_of(6 * MS, 0, None)
    assert flat is not None
    assert flat.times is None


def test_e60_5_jitter_is_shaky_above_double_and_from_3_ms() -> None:
    """E.60 #5: both conditions, and never without a figure.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    cases = {(2.9, 0.1): False, (3.0, 1.4): True, (3.0, 1.5): False, (8.0, 4.0): False,
             (8.1, 4.0): True, (3.0, 0.0): True}  # fmt: skip
    assert {k: is_shaky(k[0] * MS, k[1] * MS) for k in cases} == cases
    assert not is_shaky(None, 1.0)
    assert not is_shaky(9_000.0, None)


def figure(values: list[float], every: int = 1) -> float | None:
    """Work out the usual figure of consecutive steps.

    Args:
        values: The value of each step with a reading.
        every: Steps of 15 minutes from one to the next.

    Returns:
        float | None: The figure.

    Raises:
        None
    """
    return usual_of({n * every * 900: value for n, value in enumerate(values)})


def test_e60_1_a_new_level_is_usual_after_a_week() -> None:
    """E.60 #1, #2: the median of 14 days turns when more than half of them are new; 3 days first.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    day = 96
    before = [33.0] * (14 * day)
    assert figure(before[7 * day - 1 :] + [38.0] * (7 * day - 1)) == 33.0
    assert figure(before[7 * day + 1 :] + [38.0] * (7 * day + 1)) == 38.0
    assert figure([1.0] * 200 + [2.0] * 200) == 1.5  # an even count: the middle of the two
    assert figure([4.0, 9.0, 2.0] * 101) == 4.0


def test_e60_2_three_days_of_readings_however_often_a_device_is_polled() -> None:
    """E.60 #2: hours with a reading count, so a device polled once an hour needs 3 days, not 12.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    for every in (1, 2, 4):  # a reading in each step, each half hour, each hour
        steps = USUAL_HOURS * 4 // every
        assert figure([5.0] * steps, every) == 5.0
        assert figure([5.0] * (steps - 4 // every), every) is None
    assert figure([]) is None


@pytest.mark.parametrize(("newest", "verdict"), [
    ([90, 33, 33], 33), ([33, 90, 34], 34), ([90, 80, 33], 80), ([90, 80, 85, 33, 33], 85),
    ([90, 40], 40), ([10, 30], 30), ([90], None), ([], None),
])  # fmt: skip
def test_e60_3_one_slow_poll_judges_nothing(newest: list[float], verdict: float | None) -> None:
    """E.60 #3, #5: two of the last three polls decide; of two, the one nearer to the usual.

    Args:
        newest: The last polls, the newest first.
        verdict: The figure that is judged.

    Returns:
        None

    Raises:
        None
    """
    assert judged(newest, 33) == verdict
    assert judged(newest, None) is None


def test_e60_6_the_largest_moves_win_and_a_short_line_does_not_take_every_place() -> None:
    """E.60 #6: a large move before a smaller one; under 3 ms the usual delay counts as 3 ms.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """

    def size(now: float, usual: float) -> tuple[bool, float]:
        """Return how much a move matters.

        Args:
            now: The delay now, in ms.
            usual: The usual delay, in ms.

        Returns:
            tuple[bool, float]: The size.

        Raises:
            None
        """
        move = move_of(now * MS, usual * MS, 5 * MS)
        assert isinstance(move, Move)
        return move_size(move, usual * MS)

    assert size(300, 33) > size(6, 0.2) > size(60, 33)
    assert size(5.1, 2.9) > size(40, 33)


def test_e60_13_octets_are_the_counters_own() -> None:
    """E.60 #13, RATE-004: exact over a wrap, nothing for a reset, an estimate without a counter.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    minute = 60_000_000
    t = Tally()
    t.sample(1 << 60, None, None, WIDE)  # a first sample says nothing yet
    assert (t.octets, t.measured_us) == (0, 0)
    grown = 7_499_999_999_993  # a rate as a float loses the last octets, the counters don't
    t.sample((1 << 60) + grown, grown * 8 / 60.0000004, minute, WIDE)
    assert (t.octets, t.measured_us) == (grown, minute)
    t.sample(500, None, None, WIDE)  # a reset: the counter starts again, and no time is counted
    t.sample(1_500, 1_000 * 8 / 60, minute, WIDE)
    assert (t.octets, t.measured_us) == (grown + 1_000, 2 * minute)
    narrow = Tally(before=NARROW - 100)
    narrow.sample(400, 500 * 8 / 60, minute, NARROW)
    assert narrow.octets == 500
    lost = Tally(before=10)  # another sample stood between them, and it was lost
    lost.sample(9_000, 3_000 * 8 / 60, minute, WIDE)
    lost.sample(None, 100 * 8 / 60, minute, WIDE)
    assert (lost.octets, lost.before) == (3_100, 9_000)
    early = Tally()
    early.sample(100, 8.0, minute, WIDE, counts=False)  # before the window: remembered only
    early.sample(160, 8.0, minute, WIDE)
    assert (early.octets, early.measured_us) == (60, minute)


def test_e60_14_a_bucket_counts_only_its_measured_share() -> None:
    """E.60 #14: 10 samples of 15 measure 10 minutes; without a rate nothing is counted.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    t = Tally()
    quarter = 900_000_000
    t.bucket(8_000.0, 10, 15, quarter)
    assert (t.octets, t.measured_us) == (600_000, 600_000_000)
    t.bucket(None, 0, 15, quarter)
    t.bucket(8_000.0, 16, 15, quarter)  # one sample more than meant is still one quarter of an hour
    assert (t.octets, t.measured_us) == (1_500_000, 1_500_000_000)
    t.bucket(8_000.0, 15, 15, quarter // 3)  # 5 of its minutes are in the window
    t.bucket(8_000.0, 15, 15, -1)  # it lies outside
    assert (t.octets, t.measured_us) == (1_800_000, 1_800_000_000)
