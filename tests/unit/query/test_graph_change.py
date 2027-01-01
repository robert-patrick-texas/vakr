"""The graphs of an interface over the time at which another collector took over (E.87 #4, #5, #7).

Requirement and test IDs: MPOS-008 (never joined, one counter once), MPOS-009, MPOS-T10, RATE-004.

Dependencies:
    pytest; tests.unit.query.choice_testkit.

Example:
    $ uv run pytest tests/unit/query/test_graph_change.py
"""

from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest

from tests.unit.query.choice_testkit import EAST, Counted, choices, seen
from tests.unit.query.query_testkit import NOW, Fleet
from vakr.domain.collector_choice import CollectorChoice, CollectorMode, chosen
from vakr.domain.interfaces import Interface
from vakr.domain.series import TimeWindow
from vakr.query.history import HistoryQueries
from vakr.query.history_requests import GraphKind, GraphRequest, TimeRange
from vakr.query.history_views import GraphView, SeriesView
from vakr.query.read_by import NOBODY
from vakr.query.reads_from import stretches

OFF, PING, ON = CollectorMode.OFF, CollectorMode.PING, CollectorMode.ON
CHANGE = NOW - timedelta(minutes=30)
WHOLE, BEFORE, AFTER = range(60, 0, -1), range(60, 30, -1), range(30, 0, -1)


def _hours(back: float, until: float = 0) -> GraphRequest:
    """Ask for a window.

    Args:
        back: Its start, in hours before ``NOW``.
        until: Its end.

    Returns:
        GraphRequest: The request.

    Raises:
        None
    """
    start, end = NOW - timedelta(hours=back), NOW - timedelta(hours=until)
    return GraphRequest(TimeRange(None, start, end))


def _changed(
    from_east: range | None, from_west: range | None, /, **modes: CollectorMode
) -> tuple[Fleet, Interface, HistoryQueries]:
    """Build one device whose collectors were chosen 30 minutes ago.

    Args:
        from_east: The minutes in which East read it, 100 Mbit/s.
        from_west: The minutes in which West did, 200 Mbit/s.
        **modes: What was chosen.

    Returns:
        tuple[Fleet, Interface, HistoryQueries]: The fleet, the port, and the history on East.

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    device = fleet.device("sw", collector_choices=choices(fleet, CHANGE, **modes))
    port = fleet.interface(device, "Gi1", if_type=6, if_high_speed=1000)
    for position, bps, minutes in (("east", 100e6, from_east), ("west", 200e6, from_west)):
        if minutes is not None:
            seen(fleet, port, position, bps, minutes)
    return fleet, port, HistoryQueries(fleet.uow, fleet.telemetry, EAST, fleet.clock)


def _inbound(view: GraphView | None) -> list[tuple[str, int, int, set[Any]]]:
    """Say what each inbound line of a graph has.

    Args:
        view: The graph.

    Returns:
        list[tuple[str, int, int, set[Any]]]: The label, the first and the last minute before
        ``NOW`` with a value, and the values.

    Raises:
        AssertionError: If there is no graph.
    """
    assert view is not None

    def line(s: SeriesView) -> tuple[str, int, int, set[Any]]:
        """Describe one line.

        Args:
            s: The line.

        Returns:
            tuple[str, int, int, set[Any]]: As above.

        Raises:
            None
        """
        at = [round((NOW - p.t).total_seconds() / 60) for p in s.points if p.value is not None]
        return s.label, max(at, default=-1), min(at, default=-1), {p.value for p in s.points}

    return [line(s) for s in view.series if s.metric == "in_bps"]


@pytest.mark.parametrize("grid", [False, True])
def test_mpos008_a_graph_over_a_change_has_both_lines_each_with_its_name(grid: bool) -> None:
    """E.87 #4: East's line until the change, and West's after it, never joined and no false gap.

    Args:
        grid: Read it as a custom page does, on a shared time grid.

    Returns:
        None

    Raises:
        None
    """
    _, port, history = _changed(WHOLE, WHOLE, east=OFF)  # East was asked no more, but sent late
    if grid:
        view = history.sets.graphs([port.id], GraphKind.TRAFFIC, _hours(1), grid=True).graphs[0]
    else:
        view = history.interface_graph(port.id, request=_hours(1))
    step = 2 if grid else 1
    (west, w0, w1, after), (east, e0, e1, before) = _inbound(view)
    assert (west, w0, after, east, before) == (
        "Inbound (west)", 30, {200e6}, "Inbound (east)", {100e6})  # fmt: skip
    assert w1 <= step
    assert (e0 in (60, 59), 30 < e1 <= 30 + step) == (True, True)
    assert view is not None
    assert [m for s in view.series for m in s.markers if m.kind == "gap"] == []


def test_rate004_a_change_inside_a_step_loses_no_sample_of_either() -> None:
    """E.87 #4, E.78 #10: the step has a point of each line, and neither is measured in part.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    change = NOW - timedelta(minutes=27, seconds=30)
    device = fleet.device("sw", collector_choices=choices(fleet, change, east=OFF))
    port = fleet.interface(device, "Gi1", if_type=6, if_high_speed=1000)
    for position in ("east", "west"):
        seen(fleet, port, position, 100e6, WHOLE)
    history = HistoryQueries(fleet.uow, fleet.telemetry, EAST, fleet.clock)
    day = replace(_hours(24), max_points=120)  # steps of 15 minutes
    view = history.sets.graphs([port.id], GraphKind.TRAFFIC, day, grid=True).graphs[0]
    west, east = [s for s in view.series if s.metric == "in_bps"]
    (step,) = {r.bucket_seconds for s in (west, east) for r in s.resolutions}
    assert step is not None
    assert west.points[0].t == change
    assert east.points[-1].t < change < east.points[-1].t + timedelta(seconds=step)
    assert (west.points[0].value, east.points[-1].value) == (100e6, 100e6)
    assert [p.t for p in west.partial_steps or ()] == []
    assert change not in {p.t for p in east.partial_steps or ()}


@pytest.mark.parametrize(
    ("east", "west", "modes", "lines"),
    [
        # East never reached the device: West's line has the whole window.
        (None, WHOLE, {"east": OFF}, [("Inbound (west)", 60)]),
        # A move from East to West, and back.
        (BEFORE, AFTER, {"east": OFF, "west": ON},
         [("Inbound (west)", 30), ("Inbound (east)", 60)]),
        (AFTER, BEFORE, {"east": ON, "west": OFF},
         [("Inbound (east)", 30), ("Inbound (west)", 60)]),
        # West changed, and East's pages showed East all the time.
        (WHOLE, BEFORE, {"west": PING}, [("Inbound (east)", 60)]),
        # Off after Ping only: neither had samples of East.
        (None, WHOLE, {"east": PING}, [("Inbound (west)", 60)]),
    ],
)  # fmt: skip
def test_e87_a_collector_without_a_reading_has_no_line(
    east: Any, west: Any, modes: Any, lines: Any
) -> None:
    """E.87 #4: the newest choice alone is known, so the samples decide who was there before it.

    Args:
        east: When East read the device.
        west: When West did.
        modes: What was chosen.
        lines: Each line with its first minute.

    Returns:
        None

    Raises:
        None
    """
    _, port, history = _changed(east, west, **modes)
    found = _inbound(history.interface_graph(port.id, request=_hours(1)))
    assert [(label, start) for label, start, _, _ in found] == lines


def test_rate004_west_without_a_reading_after_the_change_is_a_gap_with_its_name() -> None:
    """E.87 #4: West shall read the device and gets nothing: the graph shows that, and East's past.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    _, port, history = _changed(BEFORE, None, east=OFF)
    view = history.interface_graph(port.id, request=_hours(1))
    assert view is not None
    west, east = [s for s in view.series if s.metric == "in_bps"]
    assert ([p.value for p in west.points if p.value], west.position) == ([], "west")
    assert [(m.kind, m.start, m.end) for m in west.markers] == [("gap", CHANGE, NOW)]
    assert (east.position, {p.value for p in east.points}) == ("east", {100e6})


def test_e87_a_window_before_the_change_shows_who_read_it_then() -> None:
    """E.87 #4: yesterday's graph stays as it was; with no sample of East it has West's.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    early = _hours(1, until=0.6)
    _, port, history = _changed(BEFORE, WHOLE, east=OFF)
    assert [x[0] for x in _inbound(history.interface_graph(port.id, request=early))] == [
        "Inbound (east)"]  # fmt: skip
    _, port, history = _changed(None, WHOLE, east=OFF)
    assert [x[0] for x in _inbound(history.interface_graph(port.id, request=early))] == [
        "Inbound (west)"]  # fmt: skip


def test_mpos009_a_collector_that_is_asked_for_has_its_whole_line() -> None:
    """E.83 #4: what East read before the choice stays readable, and nothing else is beside it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, port, history = _changed(BEFORE, WHOLE, east=OFF)
    east = fleet.collectors["east"].id
    (line,) = _inbound(history.interface_graph(
        port.id, request=GraphRequest(_hours(1).range, collector_id=east)))  # fmt: skip
    assert (line[0], line[1]) == ("Inbound (east)", 60)


def test_mpos009_nobody_reads_the_device() -> None:
    """E.83 #4: Ping only at both collectors leaves no graph, no state and no volume, with a reason.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    _, port, history = _changed(None, None, east=PING, west=PING)
    late = _hours(0.4)
    graph, strip = (history.interface_graph(port.id, request=late),
                    history.interface_timeline(port.id, late))  # fmt: skip
    assert graph is not None
    assert strip is not None
    assert (graph.available, graph.reason) == (False, NOBODY)
    assert (strip.available, strip.reason) == (False, NOBODY)
    assert history.sets.volumes([port.id], late).interfaces[0].positions == ()


def test_mpos_t10_a_volume_counts_each_counter_once() -> None:
    """MPOS-T10, E.87 #5: East counts until the change and West after it, whoever polled too.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    _, port, history = _changed(WHOLE, WHOLE, east=OFF)
    window = TimeWindow(NOW - timedelta(hours=1), NOW)
    (view,) = history.sets.volumes([port.id], _hours(1)).interfaces
    west, east = view.positions
    assert [(p.position, p.start, p.end) for p in (west, east)] == [
        ("west", CHANGE, NOW), ("east", window.start, CHANGE)]  # fmt: skip
    counted = [p.inbound.measured_minutes for p in (west, east)]
    assert all(28 <= m <= 30 for m in counted)
    _, port, history = _changed(None, WHOLE, east=OFF)  # East never reached it
    for asked, start in ((_hours(1), window.start), (_hours(1, until=0.6), window.start)):
        (view,) = history.sets.volumes([port.id], asked).interfaces
        assert [(p.position, p.start) for p in view.positions] == [("west", start)]


def test_e87_a_state_strip_goes_on_over_the_change_and_names_both() -> None:
    """E.87 #5: the state is that of the port, so the time before the change is no missing data.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    _, port, history = _changed(BEFORE, AFTER, east=OFF, west=ON)
    strip = history.interface_timeline(port.id, _hours(1))
    assert strip is not None
    assert (strip.position, strip.available) == ("west", True)
    assert [(s.oper, s.start, s.end) for s in strip.segments] == [
        ("up", NOW - timedelta(hours=1), NOW)]  # fmt: skip
    assert strip.notes[-1] == "The collector was changed in this time: east, then west."
    _, port, history = _changed(None, WHOLE, east=OFF)
    strip = history.interface_timeline(port.id, _hours(1))
    assert strip is not None
    assert (strip.position, len(strip.segments), len(strip.notes)) == ("west", 1, 1)


def test_mpos006_a_collector_that_is_off_has_no_ping_graph() -> None:
    """E.87 #7: Off for the whole window is no outage; Off since a moment in it still has its line.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, port, history = _changed(None, None, east=OFF)
    fleet.clock.advance(timedelta(hours=2))
    hour = GraphRequest(TimeRange(None, NOW + timedelta(hours=1), NOW + timedelta(hours=2)))
    views = [history.device_latency(port.device_id, r) for r in (_hours(1), hour)]
    assert [[p.position for p in v.positions] for v in views if v] == [["east", "west"], ["west"]]


@pytest.mark.parametrize("then", [ON, PING])
def test_mpos006_a_window_before_the_newest_choice_has_no_ping_graph_of_what_was_off(
    then: CollectorMode,
) -> None:
    """E.87 #7: East was Off from 10 h to 2 h ago; what it is now says nothing of that time.

    Args:
        then: What East is since 2 hours ago.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    picked: tuple[CollectorChoice, ...] = ()
    for mode, hours in ((OFF, 10), (then, 2)):
        picked = chosen(picked, fleet.collectors["east"].id, mode, NOW - timedelta(hours=hours))
    device = fleet.device("sw", collector_choices=picked)
    history = HistoryQueries(fleet.uow, fleet.telemetry, EAST, fleet.clock)
    views = [history.device_latency(device.id, _hours(*w)) for w in ((8, 4), (8, 1), (12, 4))]
    assert [[p.position for p in v.positions] for v in views if v] == [
        ["west"], ["east", "west"], ["east", "west"]]  # fmt: skip


@pytest.mark.parametrize(
    ("modes", "east", "west", "lines"),
    [
        # To West for 10 minutes, and back to East.
        ([("east", OFF, 70), ("east", ON, 60)], [range(360, 70, -1), range(60, 0, -1)],
         [range(70, 60, -1)], [("east", 60, 60), ("west", 70, 10), ("east", 360, 290)]),
        # Ping only, and Off later. West reads all the time.
        ([("east", PING, 120), ("east", OFF, 30)], [range(360, 120, -1)], [range(360, 0, -1)],
         [("west", 120, 120), ("east", 360, 240)]),
    ],
)  # fmt: skip
def test_e87_a_second_change_hides_no_reading(
    modes: list[tuple[str, CollectorMode, int]], east: list[range], west: list[range],
    lines: list[tuple[str, int, int]],
) -> None:  # fmt: skip
    """E.87 #4, MPOS-T10: with two changes in the window each measured minute shows and counts once.

    Args:
        modes: What was chosen, and how many minutes ago.
        east: When East read the device.
        west: When West did.
        lines: The collector of each line, newest first, its first minute, and its minutes.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    held: tuple[CollectorChoice, ...] = ()
    for who, mode, ago in modes:
        at = NOW - timedelta(minutes=ago)
        held = chosen(held, fleet.collectors[who].id, mode, at)
    port = fleet.interface(fleet.device("sw", collector_choices=held), "Gi1", if_type=6,
                           if_high_speed=1000)  # fmt: skip
    for position, bps, parts in (("east", 100e6, east), ("west", 200e6, west)):
        for minutes in parts:
            seen(fleet, port, position, bps, minutes)
    history = HistoryQueries(fleet.uow, fleet.telemetry, EAST, fleet.clock)
    asked = _hours(6)

    view = history.interface_graph(port.id, request=asked)
    found = _inbound(view)
    assert [(label, first) for label, first, _, _ in found] == [
        (f"Inbound ({who})", first) for who, first, _ in lines]  # fmt: skip
    assert view is not None
    inbound = [s for s in view.series if s.metric == "in_bps"]
    assert [sum(p.value is not None for p in s.points) for s in inbound] == [n for _, _, n in lines]
    assert [m for s in inbound for m in s.markers if m.kind == "gap"] == []
    (volume,) = history.sets.volumes([port.id], asked).interfaces
    assert [p.position for p in volume.positions] == [who for who, _, _ in lines]
    # The first sample of a collector has no pair before it: one interval of each is not measured.
    missing = sum(p.inbound.unmeasured_minutes for p in volume.positions)
    assert missing <= len(lines)
    strip = history.interface_timeline(port.id, asked)
    assert strip is not None
    assert {s.oper for s in strip.segments} == {"up"}
    names = ", then ".join(who for who, _, _ in reversed(lines))
    assert strip.notes[-1] == f"The collector was changed in this time: {names}."


def test_e87_off_and_on_again_while_west_read_nothing_is_one_line() -> None:
    """E.87 #4, MPOS-T10: a mistake of ten minutes makes no second part, and it is a gap of ten.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    held: tuple[CollectorChoice, ...] = ()
    for mode, ago in ((OFF, 70), (ON, 60)):
        east = fleet.collectors["east"].id
        held = chosen(held, east, mode, NOW - timedelta(minutes=ago))
    port = fleet.interface(fleet.device("sw", collector_choices=held), "Gi1", if_type=6,
                           if_high_speed=1000)  # fmt: skip
    for minutes in (range(360, 70, -1), range(60, 0, -1)):
        seen(fleet, port, "east", 100e6, minutes)
    history = HistoryQueries(fleet.uow, fleet.telemetry, EAST, fleet.clock)

    (line,) = _inbound(history.interface_graph(port.id, request=_hours(6)))
    assert (line[0], line[1]) == ("Inbound (east)", 360)
    (volume,) = history.sets.volumes([port.id], _hours(6)).interfaces
    (counted,) = volume.positions
    assert (counted.position, counted.start) == ("east", NOW - timedelta(hours=6))
    assert 10 <= counted.inbound.unmeasured_minutes <= 12
    strip = history.interface_timeline(port.id, _hours(6))
    assert strip is not None
    assert (strip.position, len(strip.notes)) == ("east", 1)  # no note of a change
    day = history.interface_graph(port.id, request=_hours(24))
    assert day is not None
    assert [r.kind for r in day.references if r.kind.startswith("p95")] == ["p95_in", "p95_out"]


@pytest.mark.parametrize(("ago", "step"), [(4, 300), (20, 1800), (45, 3600), (180, 3600)])
def test_e87_a_part_has_the_step_of_the_window_or_a_finer_one(ago: int, step: int) -> None:
    """E.87 #4: a part that is shorter than a step may have finer steps, and never wider ones.

    Args:
        ago: Minutes since the change.
        step: The step of the newer line, in seconds.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    change = NOW - timedelta(minutes=ago)
    device = fleet.device("sw", collector_choices=choices(fleet, change, east=OFF))
    port = fleet.interface(device, "Gi1", if_type=6, if_high_speed=1000)
    for position in ("east", "west"):
        seen(fleet, port, position, 100e6, range(300, 0, -1))
    history = HistoryQueries(fleet.uow, fleet.telemetry, EAST, fleet.clock)
    view = history.sets.graphs([port.id], GraphKind.TRAFFIC, _hours(7 * 24), grid=True)
    west, east = [s for s in view.graphs[0].series if s.metric == "in_bps"]
    assert view.grid is not None
    assert view.grid.step_seconds == 3600
    assert [{r.bucket_seconds for r in s.resolutions} for s in (west, east)] == [{step}, {3600}]


def test_e87_volumes_over_a_change_are_read_once_for_each_collector_and_part() -> None:
    """E.87, the limits: 12 interfaces whose devices changed together make 2 reads, and not 24.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, ids = Fleet(("east", "west")), []
    for n in range(12):
        device = fleet.device(f"sw{n}", collector_choices=choices(fleet, CHANGE, east=OFF))
        port = fleet.interface(device, "Gi1", if_type=6, if_high_speed=1000)
        seen(fleet, port, "east", 100e6, BEFORE)
        seen(fleet, port, "west", 200e6, AFTER)
        ids.append(port.id)
    store = Counted(fleet.telemetry)
    found = HistoryQueries(fleet.uow, store, EAST, fleet.clock).sets.volumes(ids, _hours(1))
    assert [v.interface_id for v in found.interfaces] == ids
    assert {tuple(p.position for p in v.positions) for v in found.interfaces} == {("west", "east")}
    assert store.asked["volumes.volumes"] == 2


def test_e87_the_parts_of_a_window_cover_it_once() -> None:
    """E.87 #4: each part has one collector, and the parts follow each other.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, port, _ = _changed(None, None, east=OFF, west=ON)
    with fleet.uow() as uow:
        device = uow.devices.get(port.device_id)
    assert device is not None
    east, west = fleet.collectors["east"], fleet.collectors["west"]
    window = TimeWindow(NOW - timedelta(hours=1), NOW)
    assert stretches(device, (east, west), east.id, window) == [
        (east.id, TimeWindow(window.start, CHANGE)),
        (west.id, TimeWindow(CHANGE, NOW)),
    ]
    later = TimeWindow(CHANGE, NOW)
    assert stretches(device, (east, west), east.id, later) == [(west.id, later)]
