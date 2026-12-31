"""A port that is down: its state, and the steps that were measured only in part (E.78, SNMP-006).

The collector takes no samples of a port that is not up. It writes one status record when the
port goes down and one when it is back (E.35). So the records alone say why there is no
traffic, and a graph's step that holds the edge of an outage has the mean of a part of it.

Dependencies:
    pytest; tests.unit.query.history_testkit; the memory and SQLite telemetry stores.

Example:
    $ uv run pytest tests/unit/query/test_history_outage.py
"""

from collections.abc import Iterator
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
from vakr.domain.enums import IfAdminStatus, IfOperStatus, SeriesSource
from vakr.domain.interfaces import Interface
from vakr.domain.series import SeriesPoint, SeriesResolution, TimeWindow
from vakr.query import GraphKind, GraphRequest, RangePreset, TimeRange
from vakr.query.history_parts import partial_steps

H1 = GraphRequest(TimeRange(RangePreset.H1))
MINUTE = timedelta(minutes=1)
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
    _record(fleet, iface, 300, IfOperStatus.UP, baseline=True)
    minutes(fleet, iface, range(59, 39, -1), **UP)
    assert _states(fleet, iface) == [("up", "up", 20, 60), (None, None, 0, 39)]
    _record(fleet, iface, 39, IfOperStatus.DOWN)
    assert _states(fleet, iface) == [("up", "up", 20, 60), ("up", "down", 0, 39)]
    _record(fleet, iface, 19.01, IfOperStatus.UP)  # Stage 1 reads it just before the sample
    minutes(fleet, iface, range(19, 0, -1), **UP)
    assert _states(fleet, iface) == [("up", "up", 20, 60), ("up", "down", 0, 39),
                                     ("up", "up", 19, 19.01)]  # fmt: skip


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
    _record(fleet, iface, 180, IfOperStatus.DOWN, IfAdminStatus.DOWN)
    assert _states(fleet, iface) == [("down", "down", 0, 60)]
    _record(fleet, iface, 30, IfOperStatus.UP)
    minutes(fleet, iface, range(30, 0, -1), **UP)
    assert _states(fleet, iface) == [("down", "down", 0, 60), ("up", "up", 30, 30)]
    _record(fleet, iface, 0.5, IfOperStatus.LOWER_LAYER_DOWN)  # the newest state is not "up"
    assert _states(fleet, iface)[-1] == ("up", "lower-layer-down", 0, 0.5)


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
    fleet, device, first = physical_fleet()
    more = [fleet.interface(device, f"Gi0/0/{n}", if_type=ETHERNET) for n in (2, 3, 4)]
    away = frozenset(range(8, 25 if preset is RangePreset.H1 else 58))
    minutes(fleet, first, range(480, 0, -1), skip=away, in_bps=100.0)
    for iface in more:
        minutes(fleet, iface, range(480, 0, -1),
                in_bps=lambda m: 400 / 3 if m in away else 100.0)  # fmt: skip
    request = GraphRequest(TimeRange(preset), max_points=points)
    ids = [first.id, *(i.id for i in more)]
    found = history(fleet).sets.graphs(ids, GraphKind.TRAFFIC, request, grid=True)
    lines = [view.series[0] for view in found.graphs]
    shares = [{p.t: p.measured for p in line.partial_steps or ()} for line in lines]
    seen = 0
    for steps in zip(*(line.points for line in lines), strict=True):
        parts = [0.0 if p.value is None else share.get(p.t, 1.0)
                 for p, share in zip(steps, shares, strict=True)]  # fmt: skip
        if not any(parts):
            continue
        total = sum((p.value or 0.0) * part / max(parts)
                    for p, part in zip(steps, parts, strict=True))  # fmt: skip
        assert total <= 400.5
        seen += parts[0] < max(parts)
        if parts[0] == max(parts):
            assert total == pytest.approx(400)
    assert seen >= 1
    assert {len(line.partial_steps or ()) for line in lines[1:]} <= {0, 1}  # the first step at most


def _steps(polls: list[int]) -> list[float]:
    """Find the partial steps of polls each minute, on steps of 5 minutes over 20 minutes.

    Args:
        polls: Seconds from the start with a poll.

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
    return [p.measured for p in partial_steps(points, window, spans, 60) or ()]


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
