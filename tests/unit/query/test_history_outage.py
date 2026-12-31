"""A port that is down: its state, and the steps that were measured only in part (E.78, SNMP-006).

The collector takes no samples of a port that is not up. It writes one status record when the
port goes down and one when it is back (E.35). So the records alone say why there is no
traffic, and a graph's step that holds the edge of an outage has the mean of a part of it.

Dependencies:
    pytest; tests.unit.query.history_testkit; the memory and SQLite telemetry stores.

Example:
    $ uv run pytest tests/unit/query/test_history_outage.py
"""

from collections.abc import Iterator, Sequence
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from tests.contract import contract_samples as s
from tests.unit.query.history_testkit import (
    ETHERNET,
    history,
    minutes,
    on_sqlite,
    physical_fleet,
)
from tests.unit.query.query_testkit import NOW, Fleet
from tests.unit.query.test_timeline_status import answers
from vakr.domain.enums import IfAdminStatus, IfOperStatus, SeriesSource
from vakr.domain.interfaces import Interface
from vakr.domain.series import SeriesPoint, SeriesResolution, TimeWindow
from vakr.query import GraphKind, GraphRequest, RangePreset, TimeRange
from vakr.query.history import HistoryQueries
from vakr.query.history_parts import partial_steps
from vakr.query.history_views import SeriesView

H1 = GraphRequest(TimeRange(RangePreset.H1))
MINUTE = timedelta(minutes=1)
_NEVER: frozenset[int] = frozenset()
UP: dict[str, Any] = {"admin_status": IfAdminStatus.UP, "oper_status": IfOperStatus.UP}


@pytest.fixture(params=["memory", "sqlite"])
def port(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[tuple[Fleet, Interface]]:
    """Give a fleet with one port, on each telemetry store in turn.

    Args:
        request: Names the store.
        tmp_path: Directory of the SQLite file.

    Returns:
        Iterator[tuple[Fleet, Interface]]: The fleet and its port.

    Raises:
        None
    """
    fleet, _, iface = physical_fleet()
    if request.param == "memory":
        yield fleet, iface
        return
    with on_sqlite(fleet, tmp_path):
        yield fleet, iface


def _record(
    fleet: Fleet, iface: Interface, ago: float, oper: IfOperStatus,
    admin: IfAdminStatus = IfAdminStatus.UP, *, baseline: bool = False,
) -> None:  # fmt: skip
    """Write a status record, as Stage 1 does when the state of a port changed.

    Args:
        fleet: The fleet.
        iface: The port.
        ago: Minutes before ``NOW``.
        oper: The oper state.
        admin: The admin state.
        baseline: The collector's first record since it started.

    Returns:
        None

    Raises:
        None
    """
    fleet.write(s.status(iface.device_id, iface.id, fleet.collectors["east"].id,
                         NOW - ago * MINUTE, admin_status=admin, oper_status=oper,
                         baseline=baseline))  # fmt: skip


def _states(fleet: Fleet, iface: Interface) -> list[tuple[str | None, str | None, int, float]]:
    """Read the state timeline of the last hour.

    Args:
        fleet: The fleet.
        iface: The port.

    Returns:
        list: For each segment admin, oper, the samples, and how many minutes ago it began.

    Raises:
        None
    """
    view = history(fleet).interface_timeline(iface.id, H1)
    assert view is not None
    assert view.available
    assert [a.end for a in view.segments[:-1]] == [b.start for b in view.segments[1:]]
    assert view.segments[-1].end == NOW
    return [(x.admin, x.oper, x.samples, (NOW - x.start) / MINUTE) for x in view.segments]


def test_snmp006_the_records_say_that_a_port_was_down(port: tuple[Fleet, Interface]) -> None:
    """SNMP-006, 12.5, E.78 #3: no sample for 20 minutes; the records at its edges give the state.

    Args:
        port: The fleet and its port, on each store.

    Returns:
        None

    Raises:
        None
    """
    fleet, iface = port
    answers(fleet, iface, range(60, 0, -1))
    _record(fleet, iface, 300, IfOperStatus.UP, baseline=True)
    minutes(fleet, iface, range(59, 39, -1), **UP)
    assert _states(fleet, iface) == [("up", "up", 20, 60), (None, None, 0, 39)]
    _record(fleet, iface, 39, IfOperStatus.DOWN)
    assert _states(fleet, iface) == [("up", "up", 20, 60), ("up", "down", 0, 39)]
    _record(fleet, iface, 19.01, IfOperStatus.UP)  # Stage 1 reads it just before the sample
    minutes(fleet, iface, range(19, 0, -1), **UP)
    assert _states(fleet, iface) == [("up", "up", 20, 60), ("up", "down", 0, 39),
                                     ("up", "up", 19, 19)]  # fmt: skip


def test_snmp006_a_port_that_went_down_before_the_window(port: tuple[Fleet, Interface]) -> None:
    """SNMP-006, E.35: the record before the window holds until the next one; a person shut it.

    Args:
        port: The fleet and its port, on each store.

    Returns:
        None

    Raises:
        None
    """
    fleet, iface = port
    answers(fleet, iface, range(61, 0, -1))
    _record(fleet, iface, 180, IfOperStatus.DOWN, IfAdminStatus.DOWN)
    assert _states(fleet, iface) == [("down", "down", 0, 60)]
    _record(fleet, iface, 30, IfOperStatus.UP)
    minutes(fleet, iface, range(30, 0, -1), **UP)
    assert _states(fleet, iface) == [("down", "down", 0, 60), ("up", "up", 30, 30)]


def test_invariant2_nobody_calls_a_port_down_while_its_device_is_silent(
    port: tuple[Fleet, Interface],
) -> None:
    """Invariant 2, E.19: no sample and no record is "no data", also after a record that says "up".

    Args:
        port: The fleet and its port, on each store.

    Returns:
        None

    Raises:
        None
    """
    fleet, iface = port
    _record(fleet, iface, 55, IfOperStatus.UP, baseline=True)
    minutes(fleet, iface, range(55, 40, -1), **UP)
    minutes(fleet, iface, range(20, 0, -1), **UP)
    assert _states(fleet, iface) == [(None, None, 0, 60), ("up", "up", 15, 55),
                                     (None, None, 0, 40), ("up", "up", 20, 20)]  # fmt: skip


def _circuits(
    away: Sequence[frozenset[int]], preset: RangePreset, points: int,
    now: timedelta = timedelta(),
) -> list[SeriesView]:  # fmt: skip
    """Read the traffic of circuits that carry 400 together at every minute of 8 hours.

    Args:
        away: For each circuit, the minutes before ``NOW`` in which it is down.
        preset: The window.
        points: The cap of the points.
        now: How long after ``NOW`` somebody looks; the polls went on until then.

    Returns:
        list[SeriesView]: What each carried inbound, on one time grid.

    Raises:
        None
    """
    fleet, device, first = physical_fleet()
    ports = [first, *(fleet.interface(device, f"Gi0/0/{n}", if_type=ETHERNET)
                      for n in range(2, len(away) + 1))]  # fmt: skip
    for port, own in zip(ports, away, strict=True):
        minutes(fleet, port, range(480, -int(now / MINUTE) - 1 if now else 0, -1), skip=own,
                in_bps=lambda m: 400 / sum(m not in one for one in away))  # fmt: skip
    fleet.clock.advance(now)
    request = GraphRequest(TimeRange(preset), max_points=points)
    ids = [p.id for p in ports]
    found = history(fleet).sets.graphs(ids, GraphKind.TRAFFIC, request, grid=True)
    return [view.series[0] for view in found.graphs]


def _sums(lines: list[SeriesView]) -> list[tuple[float, tuple[int, ...]]]:
    """Add the circuits up as the browser does (``web/src/lib/charts/sum-steps.ts``).

    Args:
        lines: What each circuit carried.

    Returns:
        list: For each step with a value the sum, and which circuits it lacks.

    Raises:
        None
    """
    shares = [{p.t: p.measured for p in line.partial_steps or ()} for line in lines]
    out = []
    for steps in zip(*(line.points for line in lines), strict=True):
        parts = [0.0 if p.value is None else share.get(p.t, 1.0)
                 for p, share in zip(steps, shares, strict=True)]  # fmt: skip
        if not any(parts):
            continue
        any_of_them = min(1.0, sum(parts))
        total = sum((p.value or 0.0) * part for p, part in zip(steps, parts, strict=True))
        lacks = tuple(n for n, part in enumerate(parts) if part < any_of_them)
        out.append((total / any_of_them, lacks))
    return out


def _line(service: HistoryQueries, iface: Interface, preset: RangePreset) -> SeriesView:
    """Read the inbound traffic of one port on a time grid.

    Args:
        service: The service.
        iface: The port.
        preset: The window.

    Returns:
        SeriesView: Its line.

    Raises:
        None
    """
    request = GraphRequest(TimeRange(preset), max_points=300)
    return (
        service.sets.graphs([iface.id], GraphKind.TRAFFIC, request, grid=True).graphs[0].series[0]
    )


@pytest.mark.parametrize("preset", [RangePreset.H1, RangePreset.H24, RangePreset.D7])
@pytest.mark.parametrize("points", [150, 300])
def test_e78_6_four_circuits_never_carry_more_than_they_did(
    preset: RangePreset, points: int
) -> None:
    """RATE-004, E.78 #1, #6: four circuits carry 400 together; one is down, three take it over.

    The browser counts a step for the share that was measured. So no step has more than 400,
    and each one that the outage touches is known.

    Args:
        preset: The window.
        points: The cap of the points.

    Returns:
        None

    Raises:
        None
    """
    away = frozenset(range(8, 25 if preset is RangePreset.H1 else 58))
    lines = _circuits([away, _NEVER, _NEVER, _NEVER], preset, points)
    sums = _sums(lines)
    assert [total for total, _ in sums] == [pytest.approx(400, abs=0.5)] * len(sums)
    assert {names for _, names in sums} == {(), (0,)}
    assert {len(line.partial_steps or ()) for line in lines[1:]} <= {0, 1}  # the first step at most


@pytest.mark.parametrize("preset", [RangePreset.H24, RangePreset.D7])
@pytest.mark.parametrize("points", [150, 300])
@pytest.mark.parametrize("each", [1, 2])
def test_e78_10_circuits_reloaded_in_turn_make_no_false_peak(
    preset: RangePreset, points: int, each: int
) -> None:
    """RATE-004, E.78 #10: two routers are away for 10 minutes each, 5 minutes apart.

    Args:
        preset: The window.
        points: The cap of the points.
        each: The circuits of each router.

    Returns:
        None

    Raises:
        None
    """
    away = [frozenset(range(40, 50))] * each + [frozenset(range(25, 35))] * each
    sums = _sums(_circuits(away, preset, points))
    assert [total for total, _ in sums] == [pytest.approx(400, abs=0.5)] * len(sums)
    named = {n for _, names in sums for n in names}
    assert named == set(range(2 * each))  # each one is named where it was away


@pytest.mark.parametrize("preset", [RangePreset.H24, RangePreset.D7])
@pytest.mark.parametrize("points", [150, 300])
def test_e78_10_a_circuit_that_is_just_back_makes_no_false_peak(
    preset: RangePreset, points: int
) -> None:
    """RATE-004, E.78 #10: away for 20 minutes and back for 2, when the newest step is not full.

    Args:
        preset: The window.
        points: The cap of the points.

    Returns:
        None

    Raises:
        None
    """
    away = frozenset(range(-15, 5))
    sums = _sums(_circuits([away, _NEVER, _NEVER, _NEVER], preset, points,
                           timedelta(minutes=18, seconds=5)))  # fmt: skip
    assert max(total for total, _ in sums) == pytest.approx(400, abs=0.5)
    assert (0,) in {names for _, names in sums}


@pytest.mark.parametrize("preset", [RangePreset.H24, RangePreset.D7])
def test_e78_10_a_changed_interval_leaves_old_steps_whole(preset: RangePreset) -> None:
    """E.78 #10: polls each 5 minutes until an hour ago, and each minute since; none was lost.

    Args:
        preset: The window.

    Returns:
        None

    Raises:
        None
    """
    fleet, _, iface = physical_fleet()
    minutes(fleet, iface, range(480, 60, -5), in_bps=100.0)
    minutes(fleet, iface, range(60, 0, -1), in_bps=100.0)
    line = _line(history(fleet), iface, preset)
    assert len(line.points) > 7
    assert len(line.partial_steps or ()) <= 1  # the one with the change


def test_e78_10_an_outage_from_before_a_longer_interval_is_seen() -> None:
    """E.78 #10: polls each minute with an outage of 50 minutes, and each 5 minutes since.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, _, iface = physical_fleet()
    minutes(fleet, iface, range(480, 60, -1), skip=frozenset(range(190, 240)), in_bps=100.0)
    minutes(fleet, iface, range(60, 0, -5), in_bps=100.0)
    line = _line(history(fleet, default_interval_s=300), iface, RangePreset.D7)
    assert line.interval_seconds == 300
    assert [round(p.measured, 1) for p in line.partial_steps or ()] == [0.2]


def _steps(polls: list[int], interval_s: float = 60) -> list[float]:
    """Find the partial steps of some polls, on steps of 5 minutes over 20 minutes.

    Args:
        polls: Seconds from the start with a poll.
        interval_s: The interval of now.

    Returns:
        list[float]: The share of each partial step.

    Raises:
        None
    """
    start = NOW - 20 * MINUTE

    def at(second: int) -> datetime:
        """Return a moment.

        Args:
            second: Seconds from the start.

        Returns:
            datetime: The moment.

        Raises:
            None
        """
        return start + timedelta(seconds=second)

    points = []
    for begun in range(0, 1200, 300):
        mine = [p for p in polls if begun <= p < begun + 300]
        points.append(SeriesPoint(at(begun), 1.0 if mine else None, first=at(min(mine, default=0)),
                                  last=at(max(mine, default=0)), valid=len(mine)))  # fmt: skip
    window = TimeWindow(start, NOW)
    spans = [SeriesResolution(SeriesSource.NATIVE, start, NOW, 300)]
    return [p.measured for p in partial_steps(points, window, spans, interval_s) or ()]


def test_e78_10_polls_at_the_edges_of_the_steps_are_no_missing_ones() -> None:
    """E.78 #10: polled each 150 s, and each 5 minutes now; 3, 1, 3 and 2 polls fall in the steps.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert _steps([1, 150, 299, 450, 600, 750, 899, 1050, 1199], 300) == []


def test_e78_6_a_late_poll_is_no_missing_one() -> None:
    """E.19, E.78 #6: one late or lost poll marks nothing; two lost ones do, and so does a gap.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    polls = list(range(50, 1200, 60))
    assert _steps(polls) == []
    assert _steps([p + 15 if p == 590 else p for p in polls]) == []  # late, into the next step
    assert _steps([p for p in polls if p != 470]) == []
    assert _steps([p for p in polls if p not in (410, 470)]) == [0.6]
    assert _steps([p for p in polls if not 570 <= p < 960]) == [0.8, 0.8]  # one poll beside a gap
    assert _steps(polls[:-1]) == []  # the newest poll is not stored yet
    later = list(range(20, 1200, 60))
    assert _steps(later[:-1]) == []  # nor here: the one before it is 100 seconds old
    assert _steps(later[:-2]) == [0.6]  # two of them: the port may be down
