"""Dropped packets through the rate rules (E.57 #2, #3; RATE-002 to RATE-007).

The two counters follow the rules of the error counters, with two
differences. An agent may lack either of them: that is a state of its own.
And a counter of drops that went back refuses its own drops alone. No other
value of the sample suffers from either.

Dependencies:
    pytest; vakr.logic.

Example:
    $ uv run pytest tests/unit/logic/test_logic_drops.py
"""

from dataclasses import replace

import pytest

from vakr.domain.enums import BaselineState, CounterFamily, UptimeContinuity
from vakr.domain.quality import BASELINE_INVALIDATING, Quality
from vakr.logic.baseline import RateContext
from vakr.logic.capacity import CapacityInputs
from vakr.logic.counters import CounterSample, counter_width
from vakr.logic.rates import compute_rates

PREV = CounterSample(CounterFamily.HC64, 10**12, 10**12, 10**9, 10**9, 5, 5,
                     in_discards=100, out_discards=2_000)  # fmt: skip
CTX = RateContext(60.0, 60.0, UptimeContinuity.CONTINUOUS, CapacityInputs(if_high_speed_mbps=1000))


def test_e57_drops_have_a_delta_and_a_rate_and_never_join_the_errors() -> None:
    """E.57 #2, RATE-007: 120 drops in 60 s are 2/s, and the error delta stays 0.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    r = compute_rates(PREV, replace(PREV, in_discards=100, out_discards=2_120), CTX)
    assert (r.baseline, r.quality) == (BaselineState.VALID, Quality.NONE)
    assert (r.in_discards.delta, r.in_discards.rate) == (0, 0.0)  # a measured zero
    assert (r.out_discards.delta, r.out_discards.rate) == (120, 2.0)
    assert (r.in_errors.delta, r.out_errors.delta) == (0, 0)


def test_e57_a_32_bit_wrap_is_accepted_as_for_errors() -> None:
    """E.57 #2, RATE-005: the counters are 32-bit on HC ports too, and a plausible wrap counts.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert counter_width("out_discards", CounterFamily.HC64) == 32
    near = replace(PREV, out_discards=2**32 - 10)
    r = compute_rates(near, replace(near, out_discards=5), CTX)
    assert (r.baseline, r.out_discards.delta) == (BaselineState.VALID, 15)
    assert r.quality == Quality.COUNTER_WRAP_32


@pytest.mark.parametrize("mbps", [1_000, 10_000, 100_000])
@pytest.mark.parametrize(
    ("before", "after"), [(50_000, 0), (50_000, 49_999)], ids=["reset", "by one"]
)
def test_e57_a_step_back_on_a_fast_port_is_never_billions_of_drops(
    mbps: int, before: int, after: int
) -> None:
    """E.57 #2, RATE-005: a reset or a step back of one is no wrap, at any speed.

    Args:
        mbps: The port's speed.
        before: The counter at the first poll.
        after: The counter 60 s later.

    Returns:
        None

    Raises:
        None
    """
    ctx = replace(CTX, capacity=CapacityInputs(if_high_speed_mbps=mbps))
    r = compute_rates(replace(PREV, out_discards=before), replace(PREV, out_discards=after), ctx)
    assert (r.out_discards.delta, r.out_discards.rate) == (None, None)
    assert r.out_discards.quality == Quality.DISCARDS_DECREASE


@pytest.mark.parametrize(("moved", "accepted"), [(98_000_000, True), (99_000_000, False)])
def test_e57_a_wrap_may_hold_the_frames_that_the_line_can_carry(moved: int, accepted: bool) -> None:
    """E.57 #2: 1 Gb/s carries 89.3 million frames of 84 octets in 60 s, and 10% is tolerance.

    Args:
        moved: Drops across the wrap.
        accepted: Whether the line could have carried them.

    Returns:
        None

    Raises:
        None
    """
    near = replace(PREV, out_discards=2**32 - 1_000_000)
    r = compute_rates(near, replace(near, out_discards=moved - 1_000_000), CTX)
    assert r.out_discards.delta == (moved if accepted else None)


@pytest.mark.parametrize("mbps", [100, 1_000, None], ids=["100 Mb/s", "1 Gb/s", "speed unknown"])
def test_e57_drops_that_went_back_are_refused_alone(mbps: int | None) -> None:
    """E.57 #2: a bad counter of drops takes neither traffic, packets nor errors with it.

    Args:
        mbps: The port's speed.

    Returns:
        None

    Raises:
        None
    """
    ctx = replace(CTX, capacity=CapacityInputs(if_high_speed_mbps=mbps))
    curr = replace(PREV, in_octets=10**12 + 7_500, in_errors=8, in_discards=130, out_discards=1)
    r = compute_rates(PREV, curr, ctx)
    assert r.baseline is BaselineState.VALID
    assert (r.in_octets.rate, r.out_packets.rate, r.in_errors.delta) == (1000.0, 0.0, 3)
    assert (r.in_discards.delta, r.out_discards.delta) == (30, None)  # the other direction stays
    assert Quality.DISCARDS_DECREASE in r.quality
    assert not r.quality & BASELINE_INVALIDATING


def test_e57_an_error_counter_that_went_back_still_refuses_the_sample() -> None:
    """E.57 #2, RATE-003: every counter but the drops puts the whole sample in doubt.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    r = compute_rates(PREV, replace(PREV, in_errors=1), replace(CTX, capacity=CapacityInputs()))
    assert r.baseline is BaselineState.INVALIDATED
    assert Quality.BASELINE_DECREASE in r.quality
    assert (r.in_octets.rate, r.out_discards.delta) == (None, None)


def test_e57_a_counter_that_the_agent_lacks_is_no_missing_field() -> None:
    """E.57 #3: each counter stands for itself, and nothing went missing.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    one = replace(PREV, out_discards=None, unsupported=("out_discards",))
    r = compute_rates(one, one, CTX)
    assert (r.baseline, r.quality) == (BaselineState.VALID, Quality.OUT_DISCARDS_UNSUPPORTED)
    assert (r.in_discards.delta, r.in_discards.quality) == (0, Quality.NONE)
    assert (r.out_discards.delta, r.out_discards.quality) == (
        None,
        Quality.OUT_DISCARDS_UNSUPPORTED,
    )
    both = replace(one, in_discards=None, unsupported=("in_discards", "out_discards"))
    first = compute_rates(None, both, CTX)
    assert first.quality == (
        Quality.BASELINE_FIRST_SAMPLE
        | Quality.IN_DISCARDS_UNSUPPORTED
        | Quality.OUT_DISCARDS_UNSUPPORTED
    )


def test_e57_the_first_count_after_an_update_gives_no_delta_yet() -> None:
    """E.57 #11: the sample before has no drops; the other rates stay, and drops wait a poll.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    before = replace(PREV, in_discards=None, out_discards=None)
    r = compute_rates(before, PREV, CTX)
    assert (r.baseline, r.quality) == (BaselineState.VALID, Quality.NONE)
    assert (r.out_discards.delta, r.out_discards.quality) == (None, Quality.BASELINE_MISSING_PRIOR)
