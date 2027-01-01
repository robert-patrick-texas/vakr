"""The reports expect polls by what a person chose for a collector (MPOS-009, E.86 #7).

One device each was set to Off, to On and to Ping only within the window. The
polls that the choice asks for count, and no others: a collector that is Off
leaves no unexplained gap, and one that was turned On is judged from then on.

Dependencies:
    pytest; tests.unit.query.acceptance_testkit; vakr.query.acceptance_*.

Example:
    $ uv run pytest tests/unit/query/test_acceptance_choice.py
"""

from datetime import datetime, timedelta

import pytest

from tests.contract import contract_samples as s
from tests.unit.query.acceptance_testkit import MINUTE, OK, T0, Fleet, SlotPlan
from vakr.domain.collector_choice import CollectorChoice, CollectorMode
from vakr.domain.enums import InterfaceLifecycle
from vakr.domain.quality import Quality
from vakr.query.acceptance_coverage_views import CollectorCoverage
from vakr.query.acceptance_request import AcceptanceRequest
from vakr.query.acceptance_views import CollectorGaps, CollectorSchedule, Verdict

ON, PING, OFF = CollectorMode.ON, CollectorMode.PING, CollectorMode.OFF
NOW = T0 + timedelta(hours=6, minutes=5)
SIX_HOURS = AcceptanceRequest(timedelta(hours=6), collector="east")
AT = T0 + timedelta(hours=3)
"""When the choice was made: in the middle of the window, at slot 180."""
PINGED = SlotPlan(quality=Quality.PING, snmp=None, sampled=frozenset())


def fleet_of(
    mode: CollectorMode | None, since: datetime = AT, *, west: bool = False,
    off_before: bool = False,
) -> Fleet:  # fmt: skip
    """Return two collectors with one device and one port, and what a person chose.

    Args:
        mode: The mode; ``None`` when nobody chose.
        since: When it was chosen.
        west: The choice is for West, and the reports of these tests judge East.
        off_before: The collector was Off until then. Without it, one of Ping only was On.

    Returns:
        Fleet: The fleet, without a poll.

    Raises:
        None
    """
    f = Fleet()
    other = s.collector("west")
    with f.uow() as uow:
        uow.collectors.add(other)
        uow.commit()
    who = other if west else f.collector
    before = ((OFF, T0 - timedelta(hours=9)),) if off_before else ()
    chosen = () if mode is None else (CollectorChoice(who.id, mode, since, before),)
    device = f.device("sw1", created_at=T0 - timedelta(days=1), collector_choices=chosen)
    f.interface(device, "Gi1", created_at=T0 - timedelta(days=1),
                lifecycle=InterfaceLifecycle.ACTIVE)  # fmt: skip
    f.health(T0, 365)
    return f


def polled(f: Fleet, first: int, last: int, plan: SlotPlan = OK) -> None:
    """Record the polls of the minutes ``first`` to ``last``.

    Args:
        f: The fleet.
        first: The first minute of the window.
        last: The one after the last.
        plan: How each went.

    Returns:
        None

    Raises:
        None
    """
    with f.uow() as uow:
        device = uow.devices.get_by_name("sw1")
    assert device is not None
    f.run(device, T0 + first * MINUTE, last - first, lambda _k: plan)


def gaps(f: Fleet) -> CollectorGaps:
    """Run the gaps report.

    Args:
        f: The fleet.

    Returns:
        CollectorGaps: Its one section.

    Raises:
        None
    """
    (section,) = f.queries(NOW).gaps(SIX_HOURS).collectors
    assert isinstance(section, CollectorGaps)
    return section


def coverage(f: Fleet, now: datetime = NOW) -> CollectorCoverage:
    """Run the coverage report.

    Args:
        f: The fleet.
        now: The report's time.

    Returns:
        CollectorCoverage: Its one section.

    Raises:
        None
    """
    (section,) = f.queries(now).coverage(SIX_HOURS).collectors
    assert isinstance(section, CollectorCoverage)
    return section


@pytest.mark.parametrize(
    ("mode", "first", "last"),
    [
        pytest.param(OFF, 0, 182, id="off at 3 h, and polled two minutes longer"),
        pytest.param(ON, 182, 365, id="on at 3 h, and polled from two minutes later"),
        pytest.param(PING, 182, 365, id="ping only at 3 h, off before"),
    ],
)
def test_mvp_acc_10_a_choice_says_when_polls_are_expected(
    mode: CollectorMode, first: int, last: int
) -> None:
    """MVP-ACC-10: no poll on the other side of the choice is no fault. A choice for West is.

    Args:
        mode: What was chosen at 3 h.
        first: The first polled minute.
        last: The one after the last.

    Returns:
        None

    Raises:
        None
    """
    for known in (True, False):
        f = fleet_of(mode, west=not known, off_before=mode is PING)
        polled(f, first, last, PINGED if mode is PING else OK)
        found = gaps(f)
        device = [r for r in found.rows if r.kind == "device"]
        assert [r.cause for r in device] == ["admin_state" if known else "unexplained"]
        assert (found.unexplained == 0) is known


def test_mvp_acc_10_a_gap_after_the_choice_still_counts() -> None:
    """MVP-ACC-10: set to On at 3 h and polled from 4 h, so an hour has no explanation.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    f = fleet_of(ON)
    polled(f, 240, 365)
    causes = [(r.cause, r.slots) for r in gaps(f).rows if r.kind == "device"]
    assert [c for c, _ in causes] == ["unexplained", "admin_state"]
    assert 55 <= causes[0][1] <= 58


def test_mvp_acc_10_a_gap_well_before_the_choice_still_counts() -> None:
    """MVP-ACC-10: Ping only at 3 h explains nothing of a fault at 1 h: polls came in between.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    f = fleet_of(PING)
    polled(f, 0, 60)
    polled(f, 90, 180)
    polled(f, 180, 365, PINGED)
    (row,) = [r for r in gaps(f).rows if r.kind == "device"]
    assert (row.cause, row.slots) == ("unexplained", 30)


def test_mvp_acc_10_a_fault_until_the_choice_is_no_time_of_off() -> None:
    """MVP-ACC-10, E.86 #7: East was On until it was set to Ping only, and had stopped before that.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    f = fleet_of(PING)
    polled(f, 0, 120)
    polled(f, 182, 365, PINGED)
    rows = [(r.cause, r.slots) for r in gaps(f).rows if r.kind == "device"]
    assert sorted(rows) == [("admin_state", 2), ("unexplained", 60)]


def test_mvp_acc_10_off_for_the_whole_window_judges_nothing() -> None:
    """MVP-ACC-10: a collector that is Off since before the window has no gap of the device.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert gaps(fleet_of(OFF, T0 - timedelta(hours=1))).devices == 0
    assert gaps(fleet_of(ON, T0 - timedelta(hours=1))).verdict is Verdict.FAIL


def test_mvp_acc_02_coverage_expects_traffic_of_a_collector_that_is_on() -> None:
    """MVP-ACC-02: Off and Ping only have no graph to fill; On has an hour, as a new port has.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert coverage(fleet_of(None)).verdict is Verdict.FAIL
    assert [coverage(fleet_of(m)).interfaces for m in (OFF, PING)] == [0, 0]
    assert not any(r.missing for r in coverage(fleet_of(ON), AT + timedelta(minutes=30)).rows)
    assert any(r.missing for r in coverage(fleet_of(ON), AT + timedelta(minutes=90)).rows)


@pytest.mark.parametrize(
    ("mode", "first", "last"), [(OFF, 0, 182), (ON, 182, 365), (None, 0, 365)]
)  # fmt: skip
def test_mvp_acc_01_no_slot_without_a_record_where_none_was_due(
    mode: CollectorMode | None, first: int, last: int
) -> None:
    """MVP-ACC-01: the count of slots without a record leaves out the time of Off.

    Args:
        mode: What was chosen at 3 h.
        first: The first polled minute.
        last: The one after the last.

    Returns:
        None

    Raises:
        None
    """
    f = fleet_of(mode)
    polled(f, first, last)
    (section,) = f.queries(NOW).schedule(SIX_HOURS).collectors
    assert isinstance(section, CollectorSchedule)
    assert section.slots_without_record == 0
