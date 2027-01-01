"""Delay now against usual, for a set of devices and each collector apart (E.60 #1 to #8, MPOS-008).

Dependencies:
    pytest; tests.unit.query.query_testkit, history_testkit.

Example:
    $ uv run pytest tests/unit/query/test_delays.py
"""

from dataclasses import replace
from datetime import timedelta
from typing import Any, cast

import pytest

from tests.contract import contract_samples as s
from tests.contract.contract_usual import pings
from tests.unit.query.history_testkit import UTC_SETTINGS, overview
from tests.unit.query.query_testkit import NOW, Fleet
from vakr.adapters.memory.telemetry_state import MemoryCurrentStateQuery
from vakr.domain.display import Moves, Shadows
from vakr.domain.enums import AdminState, CollectorState, IcmpState
from vakr.domain.ids import DeviceId, PollId, new_id
from vakr.domain.inventory import Device
from vakr.domain.quality import Quality
from vakr.domain.site_order import DevicePlace
from vakr.ports.telemetry.usual import UsualBackend
from vakr.query import DeviceListRequest, DeviceScope, OverviewQueries
from vakr.query.delay_views import DelayPosition, DelayRequest, DelaySort, DelayView, PerSite

MS = 1_000.0


def usual(fleet: Fleet, device: Device, delay_ms: float, *, jitter_ms: float = 0.5,
          position: str = "east", days: int = 5) -> None:  # fmt: skip
    """Give a device a usual delay at one collector, as the hourly pass stores it.

    Args:
        fleet: The fleet.
        device: The device.
        delay_ms: The usual delay.
        jitter_ms: The usual jitter.
        position: The collector.
        days: Days of rollups.

    Returns:
        None

    Raises:
        None
    """
    backend = cast(UsualBackend, fleet.telemetry())
    col = fleet.collectors[position].id
    start = NOW - timedelta(days=days)
    backend.rollups.write(list(pings(device.id, col, delay_ms * MS, jitter_ms * MS, start,
                                     days * 96)))  # fmt: skip
    backend.usual.refresh(NOW, older_than=NOW + timedelta(seconds=1), limit=1_000)


def ping(fleet: Fleet, device: Device, *delays_ms: float | None, position: str = "east",
         ago: float = 30, polls: int = 3, **extra: Any) -> None:  # fmt: skip
    """Record polls with these round-trip times, one each minute: three judge a device (E.60 #3).

    Args:
        fleet: The fleet.
        device: The device.
        *delays_ms: One time for each probe; ``None`` for a lost one.
        position: The collector.
        ago: Seconds before now, of the newest one.
        polls: How many polls.
        **extra: Fields of ``Fleet.poll``.

    Returns:
        None

    Raises:
        None
    """
    rtts = tuple(None if d is None else round(d * MS) for d in delays_ms)
    state = IcmpState.REACHABLE if any(r is not None for r in rtts) else IcmpState.UNREACHABLE
    snmp = {} if state is IcmpState.REACHABLE else {"snmp": None}
    for n in range(polls):
        fleet.poll(device, ago=ago + 60 * n, icmp=state, rtts=rtts, position=position,
                   **(snmp | extra))  # fmt: skip


def ask(fleet: Fleet, scope: DeviceScope | None = None, **request: Any) -> DelayView:
    """Ask for the latency of the fleet.

    Args:
        fleet: The fleet.
        scope: The grouping filter.
        **request: Fields of ``DelayRequest``.

    Returns:
        DelayView: The answer.

    Raises:
        None
    """
    return overview(fleet).delays.view(scope, DelayRequest(**request))


def only(view: DelayView, name: str) -> tuple[DelayPosition, ...]:
    """Return one device's positions.

    Args:
        view: The answer.
        name: The device.

    Returns:
        tuple[DelayPosition, ...]: Each collector's view.

    Raises:
        StopIteration: If the device is not there.
    """
    return next(r.positions for r in view.rows if r.name == name)


def test_e60_18_one_read_for_every_device_and_one_look_for_each_named_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """E.60 #18: a list looks for no device by itself; named devices read nothing of the others.

    Args:
        monkeypatch: Counts the reads.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    for position in ("east", "west"):
        fleet.health(position=position)
    devices = [fleet.device(f"sw{n}") for n in range(4)]
    for device in devices:
        ping(fleet, device, 20)
        ping(fleet, device, 30, position="west")
    looks: list[object] = []
    lists: list[object] = []
    alone, together = (
        MemoryCurrentStateQuery.device_state,
        MemoryCurrentStateQuery.all_device_states,
    )
    monkeypatch.setattr(MemoryCurrentStateQuery, "device_state",
                        lambda q, i, c, **kw: looks.append(i) or alone(q, i, c, **kw))  # fmt: skip
    monkeypatch.setattr(MemoryCurrentStateQuery, "all_device_states",
                        lambda q, c, **kw: lists.append(c) or together(q, c, **kw))  # fmt: skip
    queries = overview(fleet)
    for read in (queries.device_list, queries.overview, queries.boards.view,
                 lambda: queries.browse(DeviceScope()),
                 lambda: queries.delays.view(None, DelayRequest())):  # fmt: skip
        read()
        assert (len(lists), looks) == (2, [])  # one read for each collector
        lists.clear()
    named = frozenset(d.id for d in devices[:2])
    view = queries.delays.view(None, DelayRequest(devices=named | {new_id(DeviceId)}))
    assert (lists, len(looks)) == ([], 4)
    assert [r.name for r in view.rows] == ["sw0", "sw1"]
    assert (view.counts.devices, len(view.missing)) == (2, 1)
    assert [c.gives_data for c in view.collectors] == [True, True]


def test_e60_each_collector_is_compared_with_its_own_usual() -> None:
    """E.60 #3, #7, MPOS-008: far at one collector, usual at the other; no average anywhere.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    fleet.health()
    fleet.health(position="west")
    wan = fleet.device("wan1")
    usual(fleet, wan, 33)
    usual(fleet, wan, 70, position="west")
    ping(fleet, wan, 80, 80, 80, 80, 80)
    ping(fleet, wan, 71, 71, 71, 71, 71, position="west")
    view = ask(fleet)
    east, west = only(view, "wan1")
    assert (east.position, east.delay_ms, east.usual_delay_ms, east.usual_jitter_ms) == (
        "east", 80.0, 33.0, 0.5)  # fmt: skip
    assert east.far is not None
    assert (east.far.direction.value, east.far.large, east.far.by_ms) == ("slower", True, 47.0)
    assert (east.reason, east.stands_out, east.usual_reason) == ("high latency", True, None)
    assert (east.low_ms, east.high_ms) == (80.0, 80.0)
    assert (west.delay_ms, west.far, west.reason, west.stands_out) == (71.0, None, None, False)
    # 5 hours of steps; the one that starts now has no poll yet, and is no gap.
    assert [p.delay_ms for p in east.path or ()] == [*[None] * 19, 80.0]
    assert west.path is None
    assert (view.counts.devices, view.counts.far, view.counts.stands_out) == (1, 1, 1)
    assert [(c.position, c.gives_data, c.reason) for c in view.collectors] == [
        ("east", True, None), ("west", True, None)]  # fmt: skip
    mine = fleet.collectors["west"].id
    west_only = ask(fleet, listed=DeviceListRequest(collector=mine))
    assert [p.position for p in west_only.rows[0].positions] == ["west"]
    assert west_only.counts.far == 0


def test_e60_nothing_is_guessed_without_a_reading_or_a_figure() -> None:
    """E.60 #2, #7, invariants 1, 2: an old reading, a sick collector, 2 days of data.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    fleet.health()
    fleet.health(position="west", state=CollectorState.DEGRADED)
    young, old, _ = (fleet.device(n) for n in ("young", "old", "never"))
    usual(fleet, young, 5, days=2)
    usual(fleet, old, 5)
    ping(fleet, young, 90, 90, 90, 90, 90)
    ping(fleet, old, 90, 90, 90, 90, 90, ago=3_600)
    ping(fleet, old, None, None, None, None, None, position="west")
    view = ask(fleet, sort=DelaySort.NAME)
    east, west = only(view, "young")
    assert (east.delay_ms, east.usual_delay_ms, east.far, east.shaky) == (90.0, None, None, False)
    assert east.usual_reason == "not known yet: fewer than 3 days of readings"
    assert west.usual_reason == "not known yet: the collector has not worked it out"
    east, west = only(view, "old")
    assert (east.delay_ms, east.loss_percent, east.jitter_ms) == (None, None, None)
    assert (east.measured_at, east.reason) == (NOW - timedelta(hours=1), "no fresh observation")
    assert (east.stands_out, east.usual_delay_ms, east.high_ms) == (False, 5.0, 90.0)
    assert (west.reason, west.stands_out, west.loss_percent) == ("collector degraded", False, None)
    assert [(p.delay_ms, p.measured_at, p.low_ms) for p in only(view, "never")] == [
        (None, None, None)] * 2  # fmt: skip
    counts = view.counts
    assert (counts.no_answer, counts.no_reading, counts.usual_unknown) == (0, 2, 2)
    assert [(c.position, c.gives_data, c.reason) for c in view.collectors] == [
        ("east", True, None), ("west", False, "collector degraded")]  # fmt: skip
    blind = OverviewQueries(fleet.uow, None, UTC_SETTINGS, fleet.clock).delays
    dark = blind.view(None, DelayRequest())
    assert (dark.available, dark.counts.no_answer, dark.counts.no_reading) == (False, 0, 3)
    assert dark.reason == "no telemetry database yet"
    assert {p.reason for r in dark.rows for p in r.positions} == {"telemetry unavailable"}


def unsteady(fleet: Fleet, device: Device, *ago: float) -> None:
    """Record polls with the usual delay of 21 ms and a high jitter.

    Args:
        fleet: The fleet.
        device: The device.
        *ago: Seconds before now, one for each poll.

    Returns:
        None

    Raises:
        None
    """
    col = fleet.collectors["east"].id
    for seconds in ago:
        at, pid = NOW - timedelta(seconds=seconds), new_id(PollId)
        fleet.write(s.poll(device.id, col, at, poll_id=pid),
                    s.snmp(device.id, col, at, poll_id=pid),
                    s.icmp(device.id, col, at, poll_id=pid, state=IcmpState.REACHABLE,
                           quality=Quality.NONE, rtts_us=(14_000, 14_000, 21_000, 28_000, 28_000),
                           min_rtt_us=14_000, avg_rtt_us=21_000, median_rtt_us=21_000,
                           max_rtt_us=28_000, jitter_us=6_261))  # fmt: skip


def test_e60_3_and_5_one_poll_makes_no_device_far_or_shaky() -> None:
    """E.60 #3, #5: two of the last three polls do; the delay now is the newest poll's all the same.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    fleet.health()
    names = ("spike", "over", "moved", "burst", "rough", "back", "apart")
    made = {name: fleet.device(name) for name in names}
    for device in made.values():
        usual(fleet, device, 21)
    line = [21.0] * 5
    slow = [80.0] * 5
    for name, newest_first in (("spike", (slow, line, line)), ("over", (line, slow, line)),
                               ("moved", (slow, line, slow)), ("back", (slow,)),
                               ("apart", (slow, None, None, None, slow))):  # fmt: skip
        for n, delays in enumerate(newest_first):
            if delays is not None:
                ping(fleet, made[name], *delays, ago=30 + 60 * n, polls=1)
    ping(fleet, made["burst"], *line, ago=90, polls=2)
    unsteady(fleet, made["burst"], 30)
    ping(fleet, made["rough"], *line, ago=90, polls=1)
    unsteady(fleet, made["rough"], 30, 150)
    view = ask(fleet)
    seen = {name: only(view, name)[0] for name in names}
    assert {n: (p.delay_ms, p.judged_delay_ms) for n, p in seen.items()} == {
        "spike": (80.0, 21.0), "over": (21.0, 21.0), "moved": (80.0, 80.0), "burst": (21.0, 21.0),
        "rough": (21.0, 21.0), "back": (80.0, None), "apart": (80.0, None)}  # fmt: skip
    assert [n for n, p in seen.items() if p.far is not None] == ["moved"]
    assert [n for n, p in seen.items() if p.shaky] == ["rough"]
    assert (seen["burst"].jitter_ms, seen["burst"].judged_jitter_ms) == (6.261, 0.05)
    assert (view.counts.far, view.counts.shaky, view.counts.stands_out) == (1, 1, 2)


def test_e60_9_the_answer_says_when_a_usual_figure_was_worked_out() -> None:
    """E.60 #9: an old figure does not read as a new one; none has no time.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    fleet.health()
    fleet.health(position="west")
    device = fleet.device("sw1")
    usual(fleet, device, 20)
    ping(fleet, device, *[21.0] * 5)
    fleet.clock.advance(timedelta(hours=6))
    east, west = only(ask(fleet), "sw1")
    assert (east.usual_delay_ms, east.usual_computed_at) == (20.0, NOW)
    assert (west.usual_delay_ms, west.usual_computed_at) == (None, None)


def test_e60_6_a_path_has_no_hole_where_no_poll_was_due() -> None:
    """E.60 #6, #12: a device polled once an hour; one poll that is missing is a hole.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    fleet.health()
    for name, hours in (("whole", (0, 1, 2, 3, 4)), ("holed", (0, 1, 2, 4))):
        device, col = fleet.device(name, poll_interval_s=3_600), fleet.collectors["east"].id
        usual(fleet, device, 20)
        for hour in hours:
            at = NOW - timedelta(hours=hour, minutes=10)
            fleet.write(s.poll(device.id, col, at, effective_interval_s=3_600),
                        s.icmp(device.id, col, at, rtts_us=(90_000,) * 5, min_rtt_us=90_000,
                               avg_rtt_us=90_000, median_rtt_us=90_000, max_rtt_us=90_000,
                               jitter_us=0))  # fmt: skip
    view = ask(fleet)
    path = only(view, "whole")[0].path
    assert path is not None
    assert [p.delay_ms for p in path] == [90.0] * 5
    holed = only(view, "holed")[0].path
    assert holed is not None
    assert [p.delay_ms for p in holed] == [90.0, *[None] * 7, 90.0, 90.0, 90.0]


def test_e60_what_stands_out_is_kept_and_the_worst_comes_first() -> None:
    """E.60 #5, #7: no answer, loss, far, shaky; a device in maintenance never; counts stay whole.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    fleet.health()
    names = ("ok", "down", "lossy", "far", "farther", "shaky", "fast", "mnt")
    made = {n: fleet.device(n, **({"own_admin_state": AdminState.MAINTENANCE} if n == "mnt"
                                  else {})) for n in names}  # fmt: skip
    for device in made.values():
        usual(fleet, device, 20)
    steady = [21.0] * 5
    ping(fleet, made["ok"], *steady)
    ping(fleet, made["down"], None, None, None, None, None)
    ping(fleet, made["lossy"], None, 21, 21, 21, 21)
    ping(fleet, made["far"], *[41.0] * 5)
    ping(fleet, made["farther"], *[90.0] * 5)
    unsteady(fleet, made["shaky"], 30, 90, 150)
    ping(fleet, made["fast"], *[10.0] * 5)
    ping(fleet, made["mnt"], None, 90, 90, 90, 90)
    view = ask(fleet, stands_out=True)
    assert [(r.name, r.positions[0].reason) for r in view.rows] == [
        ("down", "no answer"), ("lossy", "packet loss"), ("farther", "high latency"),
        ("far", "high latency"), ("fast", "faster than usual"), ("shaky", "high jitter"),
    ]  # fmt: skip
    c = view.counts
    assert (c.devices, c.stands_out, c.no_answer, c.loss, c.far, c.shaky) == (8, 6, 1, 1, 3, 1)
    assert view.total == 6
    slowest = ask(fleet, sort=DelaySort.DELAY)
    assert [r.name for r in slowest.rows] == [
        "farther", "mnt", "far", "lossy", "ok", "shaky", "fast", "down"]  # fmt: skip
    page = ask(fleet, sort=DelaySort.DELAY, listed=DeviceListRequest(offset=2, limit=2))
    assert ([r.name for r in page.rows], page.total) == (["far", "lossy"], 8)


def test_e60_4_and_6_the_admins_settings_decide_moves_and_shadows() -> None:
    """E.60 #4, #6, #19: a move of 5 ms by the setting; the largest moves of a collector get a path.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    fleet.health()
    for n in range(7):
        device = fleet.device(f"d{n}")
        usual(fleet, device, 30)
        ping(fleet, device, *[36.0 if n == 0 else 70.0 + n] * 5)
    assert ask(fleet).counts.far == 6
    with fleet.uow() as uow:
        uow.display.save(replace(uow.display.get(), moves=Moves.MS_5, shadows=Shadows.FIVE,
                                 updated_at=NOW))  # fmt: skip
        uow.commit()
    view = ask(fleet)
    assert (view.counts.far, view.moves, view.shadows) == (7, Moves.MS_5, Shadows.FIVE)
    assert [r.name for r in view.rows if r.positions[0].path] == ["d6", "d5", "d4", "d3", "d2"]
    small = only(view, "d0")[0].far
    assert small is not None
    assert (small.large, view.rows[-1].name) == (False, "d0")


def test_e60_8_one_or_four_devices_stand_for_a_site() -> None:
    """E.60 #8, #22: the key device while it has a delay; the two best and the two worst.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    fleet.health()
    big, small = fleet.site("Big", "BIG1"), fleet.site("Small", "SML1")
    made = [fleet.device(f"b{n}", site_id=big.id) for n in range(6)]
    made += [fleet.device(f"s{n}", site_id=small.id) for n in range(2)]
    for n, device in enumerate(made):
        if device.name == "b3":
            ping(fleet, device, None, None, None, None, None)
        else:
            ping(fleet, device, *[10.0 + n] * 5)
    names = [r.name for r in ask(fleet, per_site=PerSite.TWO, sort=DelaySort.NAME).rows]
    assert names == ["b0", "b1", "b3", "b5", "s0", "s1"]  # no answer is among the worst
    one: dict[str, Any] = {"per_site": PerSite.ONE, "sort": DelaySort.NAME}
    assert [r.name for r in ask(fleet, **one).rows] == ["b0", "s0"]
    with fleet.uow() as uow:
        uow.places.put([DevicePlace(made[4].id, big.id, None, True),
                        DevicePlace(made[7].id, small.id, 1)])  # fmt: skip
        uow.commit()
    assert [(r.name, r.key_device, r.place, r.site) for r in ask(fleet, **one).rows] == [
        ("b4", True, None, "Big"), ("s1", False, 1, "Small")]  # fmt: skip
    ping(fleet, made[4], None, None, None, None, None, ago=5)
    assert ask(fleet, **one).rows[0].name == "b0"
    assert ask(fleet, **one).counts.devices == 8


def test_e60_7_devices_by_id_and_by_scope() -> None:
    """E.60 #7: only the devices named; one that is unknown or filtered out is said so.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    fleet.health()
    site = fleet.site("Dallas", "DAL1")
    one, two, three = (fleet.device(n, site_id=site.id if n != "three" else None)
                       for n in ("one", "two", "three"))  # fmt: skip
    view = ask(fleet, devices=frozenset({one.id, three.id}))
    assert ([r.name for r in view.rows], view.missing) == (["one", "three"], ())
    scoped = ask(fleet, DeviceScope(site_id=site.id), devices=frozenset({two.id, three.id}))
    assert ([r.name for r in scoped.rows], scoped.missing) == (["two"], (three.id,))
    assert [r.name for r in ask(fleet, listed=DeviceListRequest("one")).rows] == ["one"]


@pytest.mark.parametrize("positions", [("east",), ("east", "west")])
def test_e60_7_a_collector_that_never_reported_gives_no_data(positions: tuple[str, ...]) -> None:
    """E.60 #7: with one collector there is no choice; a silent one says why.

    Args:
        positions: The collectors.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(positions)
    fleet.health()
    empty = [(c.gives_data, c.reason) for c in ask(fleet).collectors]
    assert empty == [(False, "no fresh ping result")] * len(positions)
    ping(fleet, fleet.device("one"), *[9.0] * 5)
    found = [(c.position, c.gives_data, c.reason) for c in ask(fleet).collectors]
    assert found == [("east", True, None), ("west", False, "no fresh ping result")][
        : len(positions)]  # fmt: skip
