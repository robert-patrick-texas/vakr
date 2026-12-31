"""History of several subjects on one time grid, and traffic volume (E.60 #10 to #14, DASH-001).

Dependencies:
    pytest; tests.unit.query.history_testkit.

Example:
    $ uv run pytest tests/unit/query/test_history_sets.py
"""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from tests.contract import contract_samples as s
from tests.unit.query.history_testkit import history, minutes, physical_fleet
from tests.unit.query.query_testkit import NOW, Fleet
from vakr.domain.errors import ValidationError
from vakr.domain.ids import CollectorId, DeviceId, InterfaceId, new_id
from vakr.domain.series import SeriesPoint, TimeWindow
from vakr.query import GraphKind, GraphRequest, RangePreset, SourceChoice, TimeRange
from vakr.query.history_grid import grid_request, without_false_gaps
from vakr.query.history_limits import DEVICES_PER_REQUEST, GRAPHS_PER_REQUEST, GRID_POINTS
from vakr.query.poll_intervals import PollIntervals

HOUR = GraphRequest(TimeRange(RangePreset.H1))


def pinged(fleet: Fleet, device: DeviceId, ago: range, *, position: str = "east", every: int = 60
           ) -> None:  # fmt: skip
    """Write polls with a ping result, some minutes before now.

    Args:
        fleet: The fleet.
        device: The device.
        ago: Minutes before now.
        position: The collector.
        every: The interval that each poll used, in seconds.

    Returns:
        None

    Raises:
        None
    """
    col = fleet.collectors[position].id
    for m in ago:
        at = NOW - timedelta(minutes=m)
        fleet.write(s.poll(device, col, at, effective_interval_s=every), s.icmp(device, col, at))


@pytest.mark.parametrize(("preset", "points", "step"), [
    (RangePreset.H1, 300, 120), (RangePreset.H6, 300, 120), (RangePreset.H24, 300, 300),
    (RangePreset.D7, 300, 3600), (RangePreset.H24, 120, 900), (RangePreset.H24, 1200, 300),
    (RangePreset.H1, 10, 600),
])  # fmt: skip
def test_e60_11_the_step_follows_from_the_window_and_the_cap(
    preset: RangePreset, points: int, step: int
) -> None:
    """E.60 #11, #12: never finer than 2 minutes, never more than 300 points; it starts on a step.

    Args:
        preset: The range.
        points: The cap asked for.
        step: The step that follows, in seconds.

    Returns:
        None

    Raises:
        None
    """
    now = datetime(2026, 10, 20, 12, 7, 31, tzinfo=UTC)
    request, grid = grid_request(GraphRequest(TimeRange(preset), max_points=points), now, None)
    assert (grid.step_seconds, grid.preset, grid.end) == (step, preset.value, now)
    assert grid.start.timestamp() % step == 0
    assert now - grid.start - timedelta(seconds=step) < request.range.resolve(now)[0].duration
    assert (grid.end - grid.start).total_seconds() / step <= min(points, GRID_POINTS)
    again, same = grid_request(request, now + timedelta(minutes=3), None)
    assert (again.range, same.start, same.step_seconds) == (request.range, grid.start, step)


def test_e60_11_a_window_from_the_summaries_has_steps_of_15_minutes_at_least() -> None:
    """E.60 #11: the older tier's step holds for the whole grid; 7 days is the longest window.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    short = GraphRequest(TimeRange(start=NOW - timedelta(minutes=20), end=NOW))
    for request, horizon in ((HOUR, NOW - timedelta(minutes=30)), (short, NOW),
                             (GraphRequest(HOUR.range, SourceChoice.ROLLUP), None)):  # fmt: skip
        fixed, grid = grid_request(request, NOW, horizon)
        assert (grid.step_seconds, fixed.step_s) in ((900, 900), (1800, 1800))
    with pytest.raises(ValidationError, match="7 days"):
        grid_request(GraphRequest(TimeRange(RangePreset.D30)), NOW, None)


def test_e60_12_an_empty_step_is_a_gap_only_when_a_poll_is_missing() -> None:
    """E.60 #12, invariant 1: polls every 5 minutes on steps of 2; one missing poll is a gap.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    start = NOW - timedelta(minutes=30)
    window = TimeWindow(start, NOW)

    def line(polls: list[int], interval: int) -> list[tuple[int, bool]]:
        """Return the steps left on a grid of 2 minutes: the minute, and whether it has a value.

        Args:
            polls: Minutes with a poll.
            interval: The poll interval in seconds.

        Returns:
            list[tuple[int, bool]]: The steps.

        Raises:
            None
        """
        points = []
        for m in range(0, 30, 2):
            taken = [start + timedelta(minutes=p) for p in polls if p - p % 2 == m]
            points.append(SeriesPoint(start + timedelta(minutes=m), 1.0 if taken else None,
                                      first=min(taken, default=None),
                                      last=max(taken, default=None)))  # fmt: skip
        left = without_false_gaps(points, window, PollIntervals(interval))
        return [((p.timestamp - start).seconds // 60, p.value is not None) for p in left]

    assert line([1, 6, 11, 16, 21, 26], 300) == [(m, True) for m in (0, 6, 10, 16, 20, 26)]
    missing = line([1, 6, 16, 21, 26], 300)
    assert [m for m, there in missing if not there] == [8, 10, 12, 14]
    assert line([], 300) == [(m, False) for m in range(0, 30, 2)]
    late = line([m for m in range(30) if m not in (10, 11, 12, 13)], 60)
    assert [m for m, there in late if not there] == [10, 12]
    ended = line([1, 6, 11], 300)
    assert [m for m, there in ended if not there] == list(range(12, 30, 2))


def test_e60_12_one_missing_poll_shows_when_the_interval_is_the_step() -> None:
    """E.60 #12, STORE-012: 24 hours of polls each 5 minutes, on steps of 5 minutes; one missing.

    The shared grid says what the device's own graph says. A poll that comes late, into the
    next step, leaves an empty step too, and that one is no gap.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    device = fleet.device("sw1")
    pinged(fleet, device.id, range(1, 24 * 60, 5), every=300)
    service, day = history(fleet), GraphRequest(TimeRange(RangePreset.H24))

    def median() -> tuple[int, int, list[datetime]]:
        """Return the points and the gaps of the shared grid, and when each gap is.

        Args:
            None

        Returns:
            tuple[int, int, list[datetime]]: The points, the gaps, and their times.

        Raises:
            None
        """
        found = service.sets.reachability([device.id], day)
        assert found.grid.step_seconds == 300
        line = found.devices[0].positions[0].median
        return len(line.points), line.gaps, [p.t for p in line.points if p.value is None]

    assert median() == (288, 0, [])
    kept, lost = fleet.tele.observations, NOW - timedelta(minutes=601)
    for key in [k for k, o in kept.items() if o.timestamp == lost]:
        del kept[key]
    assert median() == (288, 1, [NOW - timedelta(minutes=605)])
    pinged(fleet, device.id, range(600, 601), every=300)  # it came a minute late instead
    assert median() == (287, 0, [])


def test_e60_10_pings_and_traffic_line_up_step_by_step() -> None:
    """E.60 #10, #11, MPOS-008: one grid for both answers; each collector apart; unknown ones said.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, device, iface = physical_fleet(("east", "west"))
    pinged(fleet, device.id, range(1, 60))
    pinged(fleet, device.id, range(1, 60, 5), position="west", every=300)
    minutes(fleet, iface, range(1, 60), skip=frozenset(range(20, 30)))
    service, stranger = history(fleet), new_id(DeviceId)
    found = service.sets.reachability([device.id, stranger, device.id], HOUR)
    traffic = service.sets.graphs([iface.id], GraphKind.TRAFFIC, HOUR, grid=True)
    assert found.grid == traffic.grid
    assert found.missing == (stranger,)
    (view,) = found.devices
    east, west = view.positions
    times = [p.t for p in east.median.points]
    assert times == [found.grid.start + n * timedelta(minutes=2) for n in range(30)]
    assert [p.t for p in east.jitter.points] == [p.t for p in east.loss.points] == times
    assert (east.median.points[3].low, east.median.points[3].high) == (1_000.0, 1_000.0)
    assert (east.probes, east.polls.measured) == ((), 59)
    assert (west.median.gaps, len(west.median.points)) == (0, 12)  # a poll each 5 minutes
    assert {p.t for p in west.median.points} <= set(times)
    inbound = traffic.graphs[0].series[0]
    assert {p.t for p in inbound.points} == set(times)
    assert inbound.gaps == 4  # 10 minutes without a sample; a step with one sample has a value
    apart = service.sets.graphs([iface.id], GraphKind.TRAFFIC, HOUR)
    assert apart.grid is None


def test_e60_10_the_requests_are_bounded() -> None:
    """SEC-019, E.60 #10, #13: how many subjects, and how long a window.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, device, iface = physical_fleet()
    sets = history(fleet).sets
    many = [new_id(DeviceId) for _ in range(DEVICES_PER_REQUEST + 1)]
    ports = [new_id(InterfaceId) for _ in range(GRAPHS_PER_REQUEST + 1)]
    month, quarter = TimeRange(RangePreset.D30), TimeRange(RangePreset.D90)
    for refused in (
        lambda: sets.reachability(many, HOUR),
        lambda: sets.reachability([], HOUR),
        lambda: sets.reachability([device.id], GraphRequest(month)),
        lambda: sets.graphs(ports, GraphKind.TRAFFIC, HOUR, grid=True),
        lambda: sets.volumes(ports, HOUR),
        lambda: sets.volumes([iface.id], GraphRequest(TimeRange(RangePreset.D400))),
    ):
        with pytest.raises(ValidationError):
            refused()
    assert sets.volumes([iface.id], GraphRequest(quarter)).available


def test_e60_13_volume_says_what_was_not_measured() -> None:
    """E.60 #13, MPOS-008, invariant 1: octets and minutes, each collector apart; nothing is null.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, _, iface = physical_fleet(("east", "west"))
    idle = fleet.interface(fleet.device("quiet"), "Gi0/0/1")
    count: dict[str, Any] = {
        "in_octets": lambda m: 1_000 * (100 - m), "in_bps": 1_000 * 8 / 60,
        "out_octets": 7, "out_bps": 0.0,
    }  # fmt: skip
    minutes(fleet, iface, range(1, 100), **count)
    minutes(fleet, iface, range(31, 60), position="west", **count)
    service, stranger = history(fleet), new_id(InterfaceId)
    found = service.sets.volumes([iface.id, stranger, idle.id], HOUR)
    assert (found.available, found.missing, len(found.notes)) == (True, (stranger,), 1)
    port, quiet = found.interfaces
    east, west = port.positions
    assert (east.position, east.inbound.octets, east.inbound.measured_minutes) == (
        "east", 60_000, 60.0)  # fmt: skip
    assert (east.inbound.unmeasured_minutes, east.exact_from) == (0.0, found.window.start)
    assert (east.outbound.octets, east.outbound.measured_minutes) == (0, 60.0)  # idle, and measured
    assert (west.inbound.octets, west.inbound.unmeasured_minutes) == (29_000, 31.0)
    assert [(p.inbound.octets, p.inbound.unmeasured_minutes) for p in quiet.positions] == [
        (None, 60.0)] * 2  # fmt: skip
    only = GraphRequest(HOUR.range, collector_id=CollectorId(fleet.collectors["west"].id))
    assert [p.position for p in service.sets.volumes([iface.id], only).interfaces[0].positions] == [
        "west"]  # fmt: skip
    dark = history(fleet, telemetry=False).sets.volumes([iface.id], HOUR)
    assert (dark.available, dark.interfaces) == (False, ())
    assert dark.reason == "telemetry unavailable: no telemetry database yet"
