"""A wide spread in the last 5 hours, and counts that claim no more than is known (E.63 #16, #28).

Dependencies:
    pytest; tests.unit.query.query_testkit, test_delays (the pings and the usual figures).

Example:
    $ uv run pytest tests/unit/query/test_delay_spread.py
"""

from dataclasses import replace

import pytest

from tests.unit.query.query_testkit import NOW, Fleet
from tests.unit.query.test_delays import ask, only, ping, unsteady, usual
from vakr.domain.display import Moves
from vakr.domain.enums import AdminState
from vakr.query.delay_views import DelayCounts

STEP = 15 * 60


def steps(fleet: Fleet, name: str, *delays_ms: float) -> None:
    """Record a device that is at its usual 33 ms now, and one poll in each earlier step.

    Args:
        fleet: The fleet.
        name: The device.
        *delays_ms: The delay of the steps before this one, the newest first.

    Returns:
        None

    Raises:
        None
    """
    device = fleet.device(name)
    usual(fleet, device, 33)
    ping(fleet, device, 33, 33, 33)
    for n, delay in enumerate(delays_ms, start=1):
        ping(fleet, device, delay, delay, delay, ago=n * STEP + 30, polls=1)


def test_e63_28_three_far_steps_are_a_wide_spread_though_the_delay_is_back() -> None:
    """E.63 #28: the bars mark a line that moved and came back; it is not far, and stands not out.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    fleet.health()
    steps(fleet, "three", 90, 33, 90, 95)
    steps(fleet, "two", 90, 33, 90)
    steps(fleet, "calm", 34, 35, 36, 30)
    view = ask(fleet)
    (three,), (two,), (calm,) = (only(view, n) for n in ("three", "two", "calm"))
    assert (three.far, three.stands_out, three.reason) == (None, False, None)
    assert three.spread is not None
    found = three.spread
    assert (found.far_steps, found.steps, found.shaky) == (3, 5, False)
    assert (found.low_ms, found.high_ms) == (33.0, 95.0)
    assert (two.spread, calm.spread, three.path) == (None, None, None)
    assert (view.counts.stands_out, view.counts.as_usual) == (0, 3)


def test_e63_28_shaky_jitter_is_a_wide_spread_and_maintenance_is_none() -> None:
    """E.63 #28, E.60 #5: jitter far above usual counts alone; a person knows of maintenance.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    fleet.health()
    for name, state in (("shaky", AdminState.ENABLED), ("quiet", AdminState.MAINTENANCE)):
        device = fleet.device(name, own_admin_state=state)
        usual(fleet, device, 21)
        ping(fleet, device, 21, 21, 21, ago=300)
        unsteady(fleet, device, 30, 90, 150)
    view = ask(fleet)
    (shaky,), (quiet,) = only(view, "shaky"), only(view, "quiet")
    assert (shaky.shaky, shaky.far) == (True, None)
    assert shaky.spread is not None
    assert (shaky.spread.shaky, shaky.spread.far_steps) == (True, 0)
    assert (quiet.spread, quiet.stands_out) == (None, False)


@pytest.mark.parametrize(("moves", "wide"), [(Moves.LARGE, False), (Moves.MS_5, True)])
def test_e63_28_the_admins_setting_says_which_moves_count(moves: Moves, wide: bool) -> None:
    """E.63 #28, E.60 #4: a step is far by the same rule as the delay now.

    Args:
        moves: The setting.
        wide: Whether steps 6 ms above the usual then make the spread wide.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    fleet.health()
    steps(fleet, "wan", 39, 39.5, 40)
    with fleet.uow() as uow:
        uow.display.save(replace(uow.display.get(), moves=moves, updated_at=NOW))
        uow.commit()
    (wan,) = only(ask(fleet), "wan")
    assert (wan.spread is not None) is wide


def test_e63_16_only_a_device_that_was_compared_is_within_its_usual() -> None:
    """E.63 #16, invariant 1: no usual figure, no reading and maintenance are never "usual".

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    fleet.health()
    for name in ("well", "new", "kept"):
        device = fleet.device(
            name, own_admin_state=AdminState.MAINTENANCE if name == "kept" else AdminState.ENABLED
        )
        if name != "new":
            usual(fleet, device, 33)
        ping(fleet, device, 33, 33, 33)
    fleet.device("silent")
    found = ask(fleet).counts
    assert found == DelayCounts(devices=4, stands_out=0, no_answer=0, loss=0, far=0, shaky=0,
                                no_reading=1, usual_unknown=2, as_usual=1, quiet=1)  # fmt: skip
