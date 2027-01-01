"""The choice of a collector, the finder of one, and a check's answer (MPOS-009, MPOS-011, E.83).

Dependencies:
    pytest, tests.contract samples.

Example:
    $ uv run pytest tests/unit/domain/test_collector_choice.py
"""

from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest

from tests.contract import contract_samples as s
from tests.contract.contract_metadata_operations import RESULT, operation
from tests.contract.contract_samples import T0
from vakr.domain.check_answers import CheckAnswer, PingAnswer, SnmpAnswer
from vakr.domain.collector_choice import (
    MODES_BEFORE,
    CollectorChoice,
    CollectorMode,
    chosen,
    strategy_at,
)
from vakr.domain.collector_finder import find_collector
from vakr.domain.enums import AdminState, ReachabilityStrategy
from vakr.domain.errors import ValidationError
from vakr.domain.ids import CollectorId, DeviceId, new_id
from vakr.domain.operations import OperationKind

EAST, WEST = new_id(CollectorId), new_id(CollectorId)
LATER = T0 + timedelta(hours=1)


def test_mpos009_a_device_that_says_nothing_is_on_everywhere() -> None:
    """MPOS-009: no choice is On, and a choice for one collector leaves the other one alone.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert s.device().mode_at(EAST) is CollectorMode.ON
    assert s.device().choice_at(EAST) is None
    device = s.device(collector_choices=chosen((), WEST, CollectorMode.PING, T0))
    assert (device.mode_at(EAST), device.mode_at(WEST)) == (CollectorMode.ON, CollectorMode.PING)


@pytest.mark.parametrize("own", list(ReachabilityStrategy))
def test_mpos009_ping_only_polls_as_the_state_ping_does(own: ReachabilityStrategy) -> None:
    """MPOS-009, ICMP-014: one rule says with what a collector polls: the state, and the choice.

    Args:
        own: The device's own strategy.

    Returns:
        None

    Raises:
        None
    """
    alone = ReachabilityStrategy.ICMP_ONLY
    assert strategy_at(CollectorMode.PING, AdminState.ENABLED, own) is alone
    assert strategy_at(CollectorMode.ON, AdminState.PING, own) is alone
    assert strategy_at(CollectorMode.ON, AdminState.ENABLED, own) is own


def test_mpos009_a_choice_keeps_its_time_until_it_changes() -> None:
    """MPOS-009: the same mode again keeps its time; On after Off is kept with a time of its own.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert chosen((), WEST, CollectorMode.ON, T0) == ()
    off = chosen((), WEST, CollectorMode.OFF, T0)
    assert chosen(off, WEST, CollectorMode.OFF, LATER) is off
    both = chosen(off, EAST, CollectorMode.PING, LATER)
    assert set(both) == {*off, CollectorChoice(EAST, CollectorMode.PING, LATER)}
    assert both == chosen(chosen((), EAST, CollectorMode.PING, LATER), WEST, CollectorMode.OFF, T0)
    on = chosen(off, WEST, CollectorMode.ON, LATER)
    assert on == (CollectorChoice(WEST, CollectorMode.ON, LATER, ((CollectorMode.OFF, T0),)),)
    assert chosen(on, WEST, CollectorMode.ON, LATER + timedelta(hours=1)) is on


def test_mpos009_a_choice_tells_the_mode_at_each_time_of_its_past() -> None:
    """E.83 #2, E.87 #4: the ten modes before this one are known, and only older ones a guess.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    on, ping, off = CollectorMode.ON, CollectorMode.PING, CollectorMode.OFF
    held: tuple[CollectorChoice, ...] = ()
    for hour, mode in enumerate((ping, off, on)):
        held = chosen(held, WEST, mode, T0 + timedelta(hours=hour))
    (choice,) = held
    assert [choice.mode_then(T0 + timedelta(hours=h)) for h in (-1, 0, 0.5, 1, 1.5, 2, 9)] == [
        on, ping, ping, off, off, on, on]  # fmt: skip
    for n in range(3, 20):
        held = chosen(held, WEST, (ping, off, on)[n % 3], T0 + timedelta(hours=n))
    (choice,) = held
    assert len(choice.before) == MODES_BEFORE
    assert choice.modes[-1] == (ping, T0 + timedelta(hours=9))
    assert choice.mode_then(T0 + timedelta(hours=8)) is on  # before what is kept: a guess
    words: Any = (("off", T0),)
    with pytest.raises(ValidationError, match="before"):
        CollectorChoice(WEST, on, T0, (*choice.before, (off, T0)))
    with pytest.raises(ValidationError, match="mode"):
        CollectorChoice(WEST, on, T0, words)


def test_mpos009_a_device_refuses_two_choices_for_one_collector() -> None:
    """MPOS-009: one choice for a collector, and nothing but choices.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    twice = tuple(CollectorChoice(WEST, m, T0) for m in (CollectorMode.OFF, CollectorMode.PING))
    for wrong in (twice, list(twice[:1]), ("off",)):
        with pytest.raises(ValidationError, match="collector_choices"):
            s.device(collector_choices=wrong)


def test_mpos009_a_collector_is_found_by_its_name_or_its_own_position() -> None:
    """E.83 #5: the exact name wins; else one collector has the word, in capitals or not.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    one, two = s.collector("poller1", position="east"), s.collector("poller2", position="west")
    three = s.collector("west", position="lab")
    assert find_collector(" poller2 ", [one, two]) == two
    assert find_collector("West", [one, two]) == find_collector("POLLER2", [one, two]) == two
    assert find_collector("west", [one, two, three]) == three  # its name, not poller2's position


def test_mpos009_the_finder_says_what_is_wrong() -> None:
    """E.83 #5: an unknown text, a shared position, and a node that knows no collector.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    one, two = s.collector("poller1", position="east"), s.collector("poller2", position="east")
    plain = s.collector("west")
    lab, west = s.collector("west", position="lab"), s.collector("poller2", position="west")
    for text, known, words in (
        ("south", [two, plain, one], "no collector 'south'; vakr knows poller1 (east), "
                                     "poller2 (east), west"),
        ("east", [one, two], "'east' is the name or the position of 2 collectors: "
                             "poller1 (east), poller2 (east); give the exact name"),
        ("West", [one, west, lab], "'West' is the name or the position of 2 collectors: "
                                   "poller2 (west), west (lab); give the exact name"),
        ("east", [], "no collector 'east'; vakr knows none yet"),
    ):  # fmt: skip
        with pytest.raises(ValidationError) as caught:
            find_collector(text, known)
        assert str(caught.value) == words
    many = [s.collector(f"p{n}") for n in range(7)]
    with pytest.raises(ValidationError, match="and 2 more"):
        find_collector("x" * 500, many)


@pytest.mark.parametrize(
    "make",
    [
        lambda: PingAnswer(1),
        lambda: PingAnswer(1, 900, "no answer"),
        lambda: PingAnswer(0, 900),
        lambda: PingAnswer(4, 900),
        lambda: PingAnswer(1, error=""),
        SnmpAnswer,
        lambda: SnmpAnswer(error="wrong passphrase", name="core1"),
        lambda: SnmpAnswer(900, description="x" * 1025),
        lambda: SnmpAnswer(900, uptime_ticks=-1),
        lambda: SnmpAnswer(900, name="a\ud800"),
        lambda: PingAnswer(1, error="a\ud800"),
        lambda: CheckAnswer(EAST, T0),
        lambda: CheckAnswer(EAST, T0, PingAnswer(1, 900)),
        lambda: CheckAnswer(EAST, T0, PingAnswer(1, 900), SnmpAnswer(900), "west is silent"),
        lambda: CheckAnswer(EAST, T0, error="x" * 501),
    ],
)
def test_mpos011_an_answer_is_a_time_or_a_reason(make: Callable[[], object]) -> None:
    """MPOS-011: an answer never has both, never neither, and never a value without a bound.

    Args:
        make: Builds an answer that breaks a rule.

    Returns:
        None

    Raises:
        None
    """
    with pytest.raises(ValidationError):
        make()


def test_mpos011_each_kind_of_operation_ends_with_what_fits_it() -> None:
    """MPOS-011, API-T06: a check ends with answers, a rediscovery with its counts.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    answer = CheckAnswer(WEST, LATER, error="west does not answer")
    check = operation(new_id(DeviceId), kind=OperationKind.CHECK).claimed(EAST, LATER)
    walk = operation(new_id(DeviceId)).claimed(EAST, LATER)
    of_west = operation(new_id(DeviceId), kind=OperationKind.CHECK, target_id=WEST)
    asked_west, east = of_west.claimed(EAST, LATER), CheckAnswer(EAST, LATER, error="no answer")
    for op in (check, asked_west):
        assert op.succeeded(LATER, (answer,)).answer == (answer,)
    assert walk.succeeded(LATER, RESULT).answer == ()
    for op, found in ((check, RESULT), (check, ()), (check, (answer, answer)), (walk, (answer,)),
                      (asked_west, (east,)), (asked_west, (answer, east))):  # fmt: skip
        with pytest.raises(ValidationError):
            op.succeeded(LATER, found)
