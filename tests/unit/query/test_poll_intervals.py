"""A window in which the poll interval of a device changed (E.19, E.56, Appendix E.82 #5, #6).

Each part of the window is judged by the interval in force in it: no false gap where
polls were fewer, and no outage hidden where they are more. The fleet here was polled
every 5 minutes and is polled every minute since.

Dependencies:
    pytest; tests.unit.query.history_testkit.

Example:
    $ uv run pytest tests/unit/query/test_poll_intervals.py
"""

from collections.abc import Collection
from datetime import timedelta

import pytest

from tests.contract import contract_samples as samples
from tests.unit.query.history_testkit import history, minutes, physical_fleet
from tests.unit.query.query_testkit import NOW, Fleet
from tests.unit.query.test_timeline_status import MINUTE, UP, answers, record, shown
from vakr.domain.enums import IfOperStatus
from vakr.domain.interfaces import Interface
from vakr.domain.series import TimeWindow
from vakr.query import poll_intervals
from vakr.query.history_limits import RangePreset
from vakr.query.history_requests import GraphKind, GraphRequest, TimeRange
from vakr.query.history_views import MarkerKind, SeriesView
from vakr.query.latency_views import SmokeMode
from vakr.query.poll_intervals import PollIntervals, read_intervals

DAY = 1440
CHANGED = 20 * 60
"""Minutes before ``NOW`` at which the interval went from 5 minutes to 1."""


def polled(
    *, changed: int = CHANGED, silent: Collection[int] = (), unread: Collection[int] = (),
) -> tuple[Fleet, Interface]:  # fmt: skip
    """Build a day of polls, each 5 minutes and then faster, with a sample and a ping for each.

    Args:
        changed: Minutes before ``NOW`` of the last poll of the 5-minute interval.
        silent: Minutes before ``NOW`` at which the device did not answer.
        unread: Minutes at which the port was not read, because it was not up.

    Returns:
        tuple[Fleet, Interface]: The fleet and its port.

    Raises:
        None
    """
    fleet, device, port = physical_fleet()
    east = fleet.collectors["east"].id
    agos = [*range(DAY, changed, -5), *range(changed, 0, -1)]
    fleet.write(*(samples.poll(device.id, east, NOW - ago * MINUTE,
                               effective_interval_s=300 if ago > changed else 60)
                  for ago in agos))  # fmt: skip
    heard = [ago for ago in agos if ago not in silent]
    answers(fleet, port, heard)
    fleet.write(*(samples.icmp(device.id, east, NOW - ago * MINUTE) for ago in heard))
    for ago in heard:
        minutes(fleet, port, range(ago, ago + 1), skip=frozenset(unread), in_bps=5.0, **UP)
    return fleet, port


def test_e82_5_a_short_outage_shows_after_the_interval_became_shorter() -> None:
    """E.82 #5, invariant 2: down for 6 minutes, in polls of a minute; "up" would be false.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, port = polled(unread=range(61, 67))
    record(fleet, port, 3000, IfOperStatus.UP)
    record(fleet, port, 66, IfOperStatus.DOWN)
    record(fleet, port, 60, IfOperStatus.UP)
    slow, fast = (DAY - CHANGED) // 5, CHANGED - 66
    assert shown(fleet, port, RangePreset.H24) == [
        (DAY, "up", slow + fast), (66, "down", 0), (60, "up", 60)]  # fmt: skip


def test_e82_5_a_device_that_was_silent_says_nothing_after_the_interval_became_shorter() -> None:
    """E.82 #5, invariant 2: a port is down all day, and its device is silent for 6 polls.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, port = polled(silent=range(61, 67), unread=range(DAY + 1))
    record(fleet, port, 3000, IfOperStatus.DOWN)
    assert shown(fleet, port, RangePreset.H24) == [(DAY, "down", 0), (66, None, 0), (60, "down", 0)]


def lines(fleet: Fleet, port: Interface, preset: RangePreset) -> dict[str, SeriesView]:
    """Read the port's traffic and its device's delay, each alone and on a shared grid.

    Args:
        fleet: The fleet.
        port: The port.
        preset: The range.

    Returns:
        dict[str, SeriesView]: The first series of each.

    Raises:
        None
    """
    service, asked = history(fleet), GraphRequest(TimeRange(preset))
    alone = service.interface_graph(port.id, GraphKind.TRAFFIC, asked)
    delay = service.device_latency(port.device_id, asked)
    assert alone is not None
    assert delay is not None
    summed = service.sets.graphs([port.id], GraphKind.TRAFFIC, asked, grid=True).graphs[0]
    group = service.sets.reachability([port.device_id], asked).devices[0]
    return {
        "traffic": alone.series[0],
        "traffic on a grid": summed.series[0],
        "delay": delay.positions[0].median,
        "delay on a grid": group.positions[0].median,
    }


def gaps(line: SeriesView) -> list[tuple[float, float]]:
    """Return the gaps of a line.

    Args:
        line: The line.

    Returns:
        list[tuple[float, float]]: The start and the end of each, in minutes before ``NOW``.

    Raises:
        None
    """
    return [((NOW - m.start) / MINUTE, (NOW - m.end) / MINUTE)
            for m in line.markers if m.kind is MarkerKind.GAP]  # fmt: skip


@pytest.mark.parametrize(("preset", "changed"), [
    (RangePreset.H6, 60), (RangePreset.H24, CHANGED), (RangePreset.H24, 60),
])  # fmt: skip
def test_e82_6_the_older_polls_of_a_slower_past_are_no_gaps(
    preset: RangePreset, changed: int
) -> None:
    """E.82 #6, E.19: no poll was missed, so no line breaks; a lost stretch of 6 minutes does.

    Args:
        preset: The range: one point for each sample, or buckets of 2 minutes.
        changed: Minutes before ``NOW`` at which the interval changed.

    Returns:
        None

    Raises:
        None
    """
    whole = lines(*polled(changed=changed), preset)
    assert {name: gaps(line) for name, line in whole.items()} == {name: [] for name in whole}
    assert {line.gaps for line in whole.values()} == {0}
    lost = range(31, 37)
    broken = lines(*polled(changed=changed, silent=lost), preset)
    for name, line in broken.items():
        (gap,) = gaps(line)
        assert gap[0] <= 37, name
        assert gap[1] >= 28, name


def test_e82_6_a_window_before_the_change_is_judged_by_its_own_interval() -> None:
    """E.82 #6: every poll of the window came at 5 minutes, and today's interval is a minute.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, port = polled(changed=60)
    past = GraphRequest(TimeRange(None, NOW - timedelta(hours=20), NOW - timedelta(hours=2)))
    view = history(fleet).interface_graph(port.id, GraphKind.TRAFFIC, past)
    assert view is not None
    assert gaps(view.series[0]) == []


def test_e82_6_a_short_window_before_the_change_has_no_gap_at_its_ends() -> None:
    """E.82 #6: a range of 8 minutes with one poll in it, from the time of polls each 5 minutes.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, port = polled(changed=60)
    past = GraphRequest(TimeRange(None, NOW - 609 * MINUTE, NOW - 601 * MINUTE))
    view = history(fleet).interface_graph(port.id, GraphKind.TRAFFIC, past)
    assert view is not None
    assert [(NOW - p.t) / MINUTE for p in view.series[0].points] == [605]
    assert gaps(view.series[0]) == []


def test_e82_6_a_series_says_the_longest_interval_of_its_window() -> None:
    """E.82 #6, E.78 #6: a step of a sum is as long as that one, or a slower past has no step.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    line = lines(*polled(changed=60), RangePreset.H6)["traffic on a grid"]
    assert (line.interval_seconds, line.longest_interval_seconds) == (60, 300)
    line = lines(*polled(changed=0), RangePreset.H6)["traffic on a grid"]
    assert line.longest_interval_seconds == 300


def test_e82_6_a_change_to_a_longer_interval_cuts_no_polls_off() -> None:
    """E.82 #6, 12.6: 23 hours of polls each minute, then each 5: more than the newest one says.

    A graph of single samples stopped at the point cap, four hours ago, and said "no samples in
    the last 3 h 56 min" of a device that answers.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, device, port = physical_fleet()
    east = fleet.collectors["east"].id
    for ago in (*range(DAY, 60, -1), *range(60, 0, -5)):
        at = NOW - ago * MINUTE
        fleet.write(samples.poll(device.id, east, at, effective_interval_s=60 if ago > 60 else 300),
                    samples.icmp(device.id, east, at))  # fmt: skip
        minutes(fleet, port, range(ago, ago + 1), in_bps=5.0)
    found = lines(fleet, port, RangePreset.H24)
    for name, line in found.items():
        assert (line.newest_at, line.truncated, gaps(line)) == (NOW - 5 * MINUTE, False, []), name
    delay = history(fleet).device_latency(device.id, GraphRequest(TimeRange(RangePreset.H24)))
    assert delay is not None
    assert (delay.positions[0].smoke_mode, delay.truncated) == (SmokeMode.MEDIAN_ENVELOPE, False)
    assert any("one bucket" in note for note in delay.notes)


def test_e82_6_the_end_of_a_window_is_judged_by_the_newest_interval() -> None:
    """E.82 #6, UI-010: the device fell silent 6 minutes ago, and the graph says so.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    found = lines(*polled(changed=60, silent=range(6)), RangePreset.H6)
    assert [gaps(found[name]) for name in ("traffic", "delay")] == [[(5.0, 0.0)]] * 2


def test_e82_6_an_interval_ends_with_its_last_poll_or_with_the_next_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """E.82 #6: where the parts are cut, also when the collector stood still or the records end.

    Args:
        monkeypatch: Sets how many records are read.

    Returns:
        None

    Raises:
        None
    """
    fleet, device, _ = physical_fleet()
    east = fleet.collectors["east"].id
    for ago, seconds in ((50, 300), (45, 300), (43, 60), (42, 60), (20, 300), (15, 300), (10, 60)):
        fleet.write(samples.poll(device.id, east, NOW - ago * MINUTE, effective_interval_s=seconds))
    window = TimeWindow(NOW - timedelta(hours=1), NOW)

    def cuts(newest: int) -> tuple[float, list[tuple[float, float]]]:
        """Read the intervals.

        Args:
            newest: The newest interval.

        Returns:
            tuple[float, list[tuple[float, float]]]: The first one; then from when each later one
            was in force, in minutes before ``NOW``.

        Raises:
            None
        """
        found = read_intervals(fleet.telemetry(), device.id, east, window, newest)
        return found.first, [((NOW - at) / MINUTE, seconds) for at, seconds in found.changes]

    assert cuts(60) == (300, [(43, 60), (41, 300), (10, 60)])
    assert cuts(300) == (300, [])  # none was longer
    monkeypatch.setattr(poll_intervals, "TIMELINE_MAX_OBSERVATIONS", 6)
    assert cuts(60) == (300, [(43, 60), (41, 300), (15, 60)])


def test_e82_6_the_parts_tile_the_window() -> None:
    """E.82 #6: each part begins where the one before it ends.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    window, cut = TimeWindow(NOW - timedelta(hours=1), NOW), NOW - timedelta(minutes=20)
    assert PollIntervals(60).parts(window) == [(window, 60)]
    assert PollIntervals(300, ((cut, 60),)).parts(window) == [
        (TimeWindow(window.start, cut), 300), (TimeWindow(cut, NOW), 60)]  # fmt: skip
