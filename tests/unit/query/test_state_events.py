"""Devices and ports that went down and came back (E.56 #8 to #11, 12.2 widget 7, MPOS-007).

Dependencies:
    pytest; tests.unit.query.query_testkit.

Example:
    $ uv run pytest tests/unit/query/test_state_events.py
"""

from collections.abc import Iterable
from datetime import timedelta
from typing import Any

import pytest

from tests.contract import contract_samples as samples
from tests.unit.query.query_testkit import NOW, RTTS, Fleet, icmp_summary
from vakr.adapters.memory.telemetry_changes import MemoryChangeQuery
from vakr.domain.enums import (
    AdminState,
    IcmpState,
    IfAdminStatus,
    IfOperStatus,
    InterestClass,
    ReachabilityStrategy,
    SnmpState,
)
from vakr.domain.errors import StorageError
from vakr.domain.ids import InterfaceId, new_id
from vakr.domain.interfaces import Interface, InterfaceAnnotation
from vakr.domain.inventory import Device
from vakr.domain.quality import Quality
from vakr.ports.telemetry.change_marks import ReachRun
from vakr.query.history import HistoryQueries
from vakr.query.outages import Seen, Turn, turns
from vakr.query.overview import OverviewQueries
from vakr.query.overview_views import EventFeed

LOST = IcmpState.UNREACHABLE
HIGH = InterfaceAnnotation(interest=InterestClass.HIGH)


def polls(fleet: Fleet, device: Device, minutes_ago: Iterable[int], *, lost: Iterable[int] = (),
          position: str = "east", **extra: Any) -> None:  # fmt: skip
    """Record a poll at each minute, some of them without an answer.

    Args:
        fleet: The stores.
        device: The device.
        minutes_ago: Minutes before ``NOW``.
        lost: The minutes at which nothing answered.
        position: The collector.
        **extra: As ``Fleet.poll``.

    Returns:
        None

    Raises:
        None
    """
    gone = set(lost)
    for m in minutes_ago:
        dead = m in gone
        fleet.poll(device, ago=60 * m, position=position,
                   icmp=LOST if dead else IcmpState.REACHABLE,
                   snmp=None if dead else SnmpState.RESPONDING, **extra)  # fmt: skip


def feed(fleet: Fleet, kind: str) -> EventFeed:
    """Return one feed of the overview.

    Args:
        fleet: The stores.
        kind: ``device_state`` or ``link_state``.

    Returns:
        EventFeed: The feed.

    Raises:
        KeyError: If the overview has no such feed.
    """
    view = OverviewQueries(fleet.uow, fleet.telemetry, clock=fleet.clock).overview()
    return {f.kind: f for f in view.events}[kind]


def told(found: EventFeed) -> list[tuple[str, int, str]]:
    """Return a feed as subject, minutes ago, and text.

    Args:
        found: The feed.

    Returns:
        list[tuple[str, int, str]]: Newest first.

    Raises:
        None
    """
    return [(r.subject, round((NOW - r.at).total_seconds() / 60), r.text) for r in found.rows]


def test_e56_8_a_device_went_down_and_came_back() -> None:
    """E.56 #8, UI-008: both moments, the time it was gone, and nothing for a steady device.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    core, steady = fleet.device("core1"), fleet.device("sw1")
    polls(fleet, core, range(60, 0, -1), lost=range(40, 28, -1))
    polls(fleet, steady, range(60, 0, -1))
    found = feed(fleet, "device_state")
    assert (found.available, found.total) == (True, 2)
    assert told(found) == [("core1", 28, "came back after 12 min"),
                           ("core1", 40, "went down: no answer to east")]  # fmt: skip
    assert [(r.change, r.device_id) for r in found.rows] == [("up", core.id), ("down", core.id)]


def test_mpos007_one_collector_in_trouble_takes_no_device_down() -> None:
    """MPOS-007, OBS-003, E.56 #9: down only when every collector that knows has lost it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    split, dead, alone = (fleet.device(n) for n in ("split", "dead", "alone"))
    # East loses its own uplink for 20 minutes, and west still reaches "split".
    polls(fleet, split, range(60, 0, -1), lost=range(40, 20, -1))
    polls(fleet, split, range(60, 0, -1), position="west")
    # Both lose "dead", west one minute later; east reaches it again first.
    polls(fleet, dead, range(60, 0, -1), lost=range(30, 10, -1))
    polls(fleet, dead, range(60, 0, -1), lost=range(29, 5, -1), position="west")
    # West stopped an hour ago: it neither hides nor delays what east sees.
    polls(fleet, alone, range(60, 0, -1), lost=range(15, 0, -1))
    polls(fleet, alone, range(90, 60, -1), position="west")
    assert told(feed(fleet, "device_state")) == [
        ("dead", 10, "came back after 19 min"),
        ("alone", 15, "went down: no answer to east"),  # west knew nothing of it then
        ("dead", 29, "went down: no answer to east or west"),
    ]


def test_mpos007_a_longer_interval_leaves_no_hole_between_two_polls() -> None:
    """MPOS-007, E.3: polled every 5 minutes, west still knows while east has its own trouble.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    core = fleet.device("core1")
    for position, lost in (("east", range(60, 30, -1)), ("west", ())):
        collector = fleet.collectors[position].id
        for m in range(120, 0, -5):
            at = NOW - timedelta(minutes=m - (position == "west"))
            gone = m in lost
            fleet.write(
                samples.poll(core.id, collector, at, effective_interval_s=300,
                             configured_interval_s=300),
                samples.icmp(core.id, collector, at, quality=Quality.NONE,
                             state=LOST if gone else IcmpState.REACHABLE,
                             rtts_us=RTTS[LOST if gone else IcmpState.REACHABLE],
                             **icmp_summary(RTTS[LOST if gone else IcmpState.REACHABLE])),
            )  # fmt: skip
    assert told(feed(fleet, "device_state")) == []


def test_obs003_a_poll_that_proves_nothing_is_no_outage() -> None:
    """OBS-003, E.56 #9, #13: a collector's own trouble, maintenance, and a pause give no event.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    for name, quality in (("trouble", Quality.COLLECTOR_DEGRADED), ("work", Quality.MAINTENANCE)):
        device = fleet.device(name)
        polls(fleet, device, range(60, 40, -1))
        polls(fleet, device, range(40, 20, -1), lost=range(40, 20, -1), icmp_quality=quality)
        polls(fleet, device, range(20, 0, -1))
    paused = fleet.device("paused")
    polls(fleet, paused, [*range(60, 40, -1), *range(20, 0, -1)])
    now_at_work = fleet.device("now at work", own_admin_state=AdminState.MAINTENANCE)
    polls(fleet, now_at_work, range(60, 0, -1), lost=range(30, 0, -1))
    fresh = fleet.device("never answered")
    polls(fleet, fresh, range(60, 0, -1), lost=range(60, 0, -1))
    assert told(feed(fleet, "device_state")) == []


@pytest.mark.parametrize(
    ("strategy", "expected"),
    [
        (ReachabilityStrategy.ICMP_GATED, [20]),
        (ReachabilityStrategy.SNMP_FALLBACK, [10]),
        (ReachabilityStrategy.SNMP_ONLY, [10]),
    ],
)
def test_e2_row_4_the_strategy_says_what_down_means(
    strategy: ReachabilityStrategy, expected: list[int]
) -> None:
    """E.2 row 4, ICMP-013: with SNMP as proof, lost pings alone take no device down.

    Args:
        strategy: The device's strategy.
        expected: Minutes ago at which it went down.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    core = fleet.device("core1", reachability=strategy)
    for m in range(40, 0, -1):
        fleet.poll(core, ago=60 * m, icmp=LOST if m <= 20 else IcmpState.REACHABLE,
                   snmp=SnmpState.TIMEOUT if m <= 10 else SnmpState.RESPONDING,
                   reachability=strategy)  # fmt: skip
    assert [at for _, at, _ in told(feed(fleet, "device_state"))] == expected


FALLBACK = ReachabilityStrategy.SNMP_FALLBACK


def test_mpos007_the_first_to_speak_after_a_silence_does_not_speak_for_all() -> None:
    """E.56 #9, MPOS-007: blocked pings, and a collector without its uplink, prove no outage.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    pause = [*range(60, 40, -1), *range(30, 0, -1)]
    edge = [*range(1450, 1430, -1), *pause]  # around the start of the feed's 24 hours too
    fleet = Fleet()
    behind = fleet.device("firewall", reachability=FALLBACK)
    for m in edge:  # the SNMP answer comes 2 s after the lost pings
        fleet.poll(behind, ago=60 * m, icmp=LOST, reachability=FALLBACK)
    assert told(feed(fleet, "device_state")) == []
    for first in ("east", "west"):
        fleet = Fleet(("east", "west"))
        core, dead = fleet.device("core1"), fleet.device("dead")
        for m in edge:
            for position in ("east", "west"):
                ago = 60 * m - (0 if position == first else 30)
                gone: dict[str, Any] = {"icmp": LOST, "snmp": None}
                fleet.poll(core, ago=ago, position=position, **(gone if position == "east" else {}))
                fleet.poll(dead, ago=ago, position=position, **gone)
        assert told(feed(fleet, "device_state")) == [], first


def test_mpos007_the_last_answer_going_stale_takes_nothing_down_alone() -> None:
    """MPOS-007: both collectors stop, the one that reached the device 40 s before the other.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    core = fleet.device("core1")
    polls(fleet, core, range(60, 30, -1), lost=range(60, 30, -1))
    for m in range(60, 30, -1):
        fleet.poll(core, ago=60 * m + 40, position="west")
    assert told(feed(fleet, "device_state")) == []
    # East goes on alone, and still gets no answer: now it is an outage, as far as anybody knows.
    polls(fleet, core, range(30, 0, -1), lost=range(30, 0, -1))
    assert [text for _, _, text in told(feed(fleet, "device_state"))] == [
        "went down: no answer to east"]  # fmt: skip


def test_mpos007_a_staggered_outage_is_still_told() -> None:
    """E.56 #8, #9: the rules after a silence do not hide or delay an outage that both saw.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    core = fleet.device("core1")
    for m in range(60, 0, -1):
        gone: dict[str, Any] = {"icmp": LOST, "snmp": None} if 40 >= m > 20 else {}
        fleet.poll(core, ago=60 * m, **gone)
        fleet.poll(core, ago=60 * m - 30, position="west", **gone)
    rows = feed(fleet, "device_state").rows
    assert [(r.at, r.text) for r in rows] == [
        (NOW - timedelta(minutes=20), "came back after 19 min"),
        (NOW - timedelta(minutes=39, seconds=30), "went down: no answer to east or west"),
    ]


def test_e56_10_what_nobody_saw_is_found_and_has_no_time() -> None:
    """E.56 #10, #11, invariant 1: after the collector's stop, neither a moment nor a length.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    lost, back, port_of = (fleet.device(n) for n in ("lost", "back", "port"))
    polls(fleet, lost, [*range(400, 330, -1), *range(30, 0, -1)], lost=range(30, 0, -1))
    polls(fleet, back, [*range(400, 330, -1), *range(30, 0, -1)], lost=range(350, 330, -1))
    polls(fleet, port_of, range(3, 0, -1))
    assert told(feed(fleet, "device_state")) == [
        ("lost", 30, "found down after a time without readings: no answer to east"),
        ("back", 30, "found up again after a time without readings"),
        ("back", 350, "went down: no answer to east"),
    ]
    rows = {r.name: r for r in fleet.queries().device_list().rows}
    assert (rows["lost"].status.label, rows["lost"].status_since) == ("Down", None)
    down, up = (fleet.interface(port_of, n, annotation=HIGH) for n in ("Gi1", "Gi2"))
    record(fleet, down, 3000, IfOperStatus.UP)
    record(fleet, down, 10, IfOperStatus.DOWN, baseline=True)
    record(fleet, down, 5, IfOperStatus.UP)
    record(fleet, up, 40, IfOperStatus.UP)
    record(fleet, up, 30, IfOperStatus.DOWN)
    record(fleet, up, 10, IfOperStatus.UP, baseline=True)
    assert told(feed(fleet, "link_state")) == [
        ("port Gi1", 5, "came back"),
        ("port Gi2", 10, "found up again after a time without readings"),
        ("port Gi1", 10, "found down after a time without readings: it lost its link"),
        ("port Gi2", 30, "went down: it lost its link"),
    ]


def test_e56_11_the_time_is_not_known_when_another_collector_still_reached_it() -> None:
    """E.56 #11, MPOS-007: east lost it 50 minutes ago, and west still reached it after that.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    core = fleet.device("core1")
    polls(fleet, core, range(60, 0, -1), lost=range(50, 0, -1))
    polls(fleet, core, [*range(60, 30, -1), *range(5, 0, -1)], lost=range(5, 0, -1),
          position="west")  # fmt: skip
    (row,) = fleet.queries().device_list().rows
    assert (row.status.label, row.status_since) == ("Down", None)


def test_e56_9_a_planned_maintenance_gives_no_turn() -> None:
    """E.56 #9 to #11: its turns are left out; what is still down after it is told, with its age.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    core, broken = fleet.device("core1"), fleet.device("broken")
    for device, last in ((core, 40), (broken, 0)):
        for m in range(120, 0, -1):
            work = Quality.MAINTENANCE if 60 >= m > 20 else Quality.NONE
            polls(fleet, device, [m], lost=range(50, last, -1), icmp_quality=work)
    before = fleet.device("before")  # it was down first, and came back in the maintenance
    for m in range(120, 0, -1):
        work = Quality.MAINTENANCE if 60 >= m > 20 else Quality.NONE
        polls(fleet, before, [m], lost=range(80, 40, -1), icmp_quality=work)
    assert told(feed(fleet, "device_state")) == [
        ("broken", 20, "still down after a maintenance: no answer to east"),
        ("before", 40, "came back after 40 min"),
        ("before", 80, "went down: no answer to east"),
    ]
    rows = {r.name: r for r in fleet.queries().device_list().rows}
    assert rows["broken"].status_since == NOW - timedelta(minutes=50)
    planned, still = (fleet.interface(core, n, annotation=HIGH) for n in ("Gi1", "Gi2"))
    for port in (planned, still):
        record(fleet, port, 3000, IfOperStatus.UP)
        record(fleet, port, 55, IfOperStatus.DOWN, quality=Quality.MAINTENANCE)
    record(fleet, planned, 35, IfOperStatus.UP, quality=Quality.MAINTENANCE)
    old = fleet.interface(core, "Gi3", annotation=HIGH)  # its maintenance was before the window
    record(fleet, old, 3000, IfOperStatus.DOWN, quality=Quality.MAINTENANCE)
    record(fleet, old, 60, IfOperStatus.UP)
    assert told(feed(fleet, "link_state")) == []


def test_e56_9_a_break_with_no_reading_is_no_turn() -> None:
    """E.56 #9: nobody knows, then down, nobody knows, then up; what comes after now is not yet so.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    lost, back = ReachRun(1_000, 2_000, False), ReachRun(9_000, 9_500, True)
    steady = ReachRun(0, 100, True)
    found = turns([[steady, lost, back]], hold_us=500, until_us=10_500)
    assert found == (Turn(1_000, True, None, (0,), Seen.FOUND),
                     Turn(9_000, False, None, (0,), Seen.FOUND))  # fmt: skip
    # East lost it just now; west's last answer still counts, whatever becomes of it later.
    east = [ReachRun(0, 900, True), ReachRun(1_000, 1_000, False)]
    assert turns([east, [ReachRun(0, 950, True)]], hold_us=500, until_us=1_100) == ()
    assert turns([east], hold_us=500, until_us=1_100) == (Turn(1_000, True, None, (0,)),)


def record(fleet: Fleet, port: Interface, minutes_ago: float, oper: IfOperStatus,
           position: str = "east", **fields: Any) -> None:  # fmt: skip
    """Store one status record of a port.

    Args:
        fleet: The stores.
        port: The port.
        minutes_ago: Minutes before ``NOW``.
        oper: Its ``ifOperStatus``.
        position: The collector.
        **fields: Other fields of the record.

    Returns:
        None

    Raises:
        None
    """
    at = NOW - timedelta(minutes=minutes_ago)
    known = {"oper_status": oper, "baseline": False} | fields
    fleet.write(samples.status(port.device_id, port.id, fleet.collectors[position].id, at, **known))


def test_e56_10_watched_ports_went_down_and_came_back() -> None:
    """E.56 #10, #3: two collectors give one event; a person's hand is named; Other gives none.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    core = fleet.device("core1")
    wan = fleet.interface(core, "Gi1", annotation=InterfaceAnnotation(is_wan_circuit=True))
    shut, other, steady = (fleet.interface(core, n, annotation=a) for n, a in (
        ("Gi2", HIGH), ("Gi3", InterfaceAnnotation()), ("Gi4", HIGH)))  # fmt: skip
    for port in (wan, shut, other):
        record(fleet, port, 3000, IfOperStatus.UP, baseline=True)  # long before the window
        record(fleet, port, 3000.5, IfOperStatus.UP, "west", baseline=True)
    for position, late in (("east", 0.0), ("west", 0.5)):
        record(fleet, wan, 30 - late, IfOperStatus.DOWN, position)
        record(fleet, wan, 20 - late, IfOperStatus.UP, position)
        record(fleet, other, 30 - late, IfOperStatus.DOWN, position)
        record(fleet, shut, 10 - late, IfOperStatus.DOWN, position,
               admin_status=IfAdminStatus.DOWN)  # fmt: skip
        # A restart writes every port again: that proves no change.
        record(fleet, steady, 5 - late, IfOperStatus.DOWN, position, baseline=True)
        record(fleet, shut, 5 - late, IfOperStatus.DOWN, position, baseline=True)
    # One that was down before the window, as west saw first, and a record that proves nothing.
    early = fleet.interface(core, "Gi5", annotation=HIGH)
    record(fleet, early, 3000, IfOperStatus.UP)
    record(fleet, early, 2000, IfOperStatus.DOWN, "west")
    record(fleet, early, 7, IfOperStatus.DOWN, "east")
    record(fleet, early, 6, IfOperStatus.UNKNOWN, "east")
    found = feed(fleet, "link_state")
    assert told(found) == [("core1 Gi2", 10, "went down: a person shut it"),
                           ("core1 Gi1", 20, "came back after 10 min"),
                           ("core1 Gi1", 30, "went down: it lost its link")]  # fmt: skip
    assert [(r.interface_id, r.change) for r in found.rows] == [
        (shut.id, "down"), (wan.id, "up"), (wan.id, "down")]  # fmt: skip


def test_e62_28_a_port_says_how_often_it_lost_its_link() -> None:
    """E.62 #28: losses in 24 hours, once for two collectors; no person's hand, no telemetry.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    core = fleet.device("core1")
    flaps, shut = fleet.interface(core, "Gi1"), fleet.interface(core, "Gi2")  # nobody watches them
    for port in (flaps, shut):
        record(fleet, port, 3000, IfOperStatus.UP, baseline=True)
    record(fleet, flaps, 2000, IfOperStatus.DOWN)  # longer ago than a day
    record(fleet, flaps, 1990, IfOperStatus.UP)
    for lost in (95, 70, 45, 20):
        for position, late in (("east", 0.0), ("west", 0.5)):
            record(fleet, flaps, lost - late, IfOperStatus.DOWN, position)
            record(fleet, flaps, lost - 3 - late, IfOperStatus.UP, position)
    record(fleet, shut, 30, IfOperStatus.DOWN, admin_status=IfAdminStatus.DOWN)
    history = HistoryQueries(fleet.uow, fleet.telemetry, clock=fleet.clock)
    assert history.links_lost(flaps.id) == 4
    assert history.links_lost(shut.id) == 0
    assert history.links_lost(new_id(InterfaceId)) is None
    assert HistoryQueries(fleet.uow, None, clock=fleet.clock).links_lost(flaps.id) is None


def test_ui014_a_feed_that_cannot_be_read_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    """UI-014: telemetry trouble is never "nothing happened".

    Args:
        monkeypatch: Breaks the read.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    polls(fleet, fleet.device("core1"), range(5, 0, -1))
    without = OverviewQueries(fleet.uow, None, clock=fleet.clock).overview().events[:2]
    assert [(f.kind, f.available) for f in without] == [("device_state", False),
                                                        ("link_state", False)]  # fmt: skip

    def broken(*_args: object, **_kwargs: object) -> None:
        """Fail as a store does.

        Args:
            *_args: Ignored.
            **_kwargs: Ignored.

        Returns:
            None

        Raises:
            StorageError: Always.
        """
        raise StorageError("disk I/O error", retryable=True)

    monkeypatch.setattr(MemoryChangeQuery, "lossy", broken)
    found = feed(fleet, "device_state")
    assert (found.available, found.reason) == (False, "telemetry unavailable: disk I/O error")


def test_e56_11_a_row_that_is_down_says_since_when() -> None:
    """E.56 #11, MPOS-007: the last collector's first loss; null for every other status.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    dead, well, never = (fleet.device(n) for n in ("dead", "well", "never"))
    old = fleet.device("old")
    for position, lost_from in (("east", 40), ("west", 38)):
        polls(fleet, dead, range(60, 0, -1), lost=range(lost_from, 0, -1), position=position)
        polls(fleet, well, range(5, 0, -1), position=position)
        polls(fleet, never, range(5, 0, -1), lost=range(5, 0, -1), position=position)
        polls(fleet, old, [2881, 2880, 1440, 2, 1], lost=[2880, 1440, 2, 1], position=position)
    rows = {r.name: r for r in fleet.queries().device_list().rows}
    assert {n: r.status.label for n, r in rows.items()} == {
        "dead": "Down", "well": "OK", "never": "Down", "old": "Down"}  # fmt: skip
    assert rows["dead"].status_since == NOW - timedelta(minutes=38)
    assert rows["old"].status_since == NOW - timedelta(days=2)  # older than the feeds' window
    assert (rows["well"].status_since, rows["never"].status_since) == (None, None)
    detail = fleet.queries().device_detail("dead")
    assert detail is not None
    assert detail.row.status_since == NOW - timedelta(minutes=38)
