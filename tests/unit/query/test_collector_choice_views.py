"""What the choice of a collector means for a device's state, its lines and its events (E.86).

West alone reaches a device, and a person set East to Off: then the device is
no longer "Reachable from west only", and nothing says "degraded" (MPOS-009).
Ping only has the verdict of its pings. Each case writes what the collectors
store, and reads it back through the query services.

Dependencies:
    pytest; tests.unit.query.query_testkit, test_query_status, test_state_events.

Example:
    $ uv run pytest tests/unit/query/test_collector_choice_views.py
"""

from datetime import datetime, timedelta

import pytest

from tests.unit.query.query_testkit import NOW, Fleet
from tests.unit.query.test_query_status import row_of
from tests.unit.query.test_state_events import feed, polls, told
from vakr.cli.status_render import render_detail
from vakr.domain.collector_choice import CollectorChoice, CollectorMode
from vakr.domain.enums import (
    AdminState,
    IcmpState,
    ReachabilityStrategy,
    SnmpState,
    StatusColor,
)
from vakr.domain.quality import Quality
from vakr.inventory.source.report import observed_status
from vakr.query.delay_views import DelayRequest
from vakr.query.delays import DelayQueries
from vakr.query.overview import OverviewQueries
from vakr.query.read_by import NOBODY
from vakr.tui.device_screen import summary_lines

ON, PING, OFF = CollectorMode.ON, CollectorMode.PING, CollectorMode.OFF
LOST = IcmpState.UNREACHABLE


def two() -> Fleet:
    """Return stores with the collectors East and West.

    Args:
        None

    Returns:
        Fleet: The stores.

    Raises:
        None
    """
    return Fleet(("east", "west"))


def choices(
    fleet: Fleet, since: datetime = NOW - timedelta(hours=1), **modes: CollectorMode
) -> tuple[CollectorChoice, ...]:
    """Return a device's choices.

    Args:
        fleet: The stores.
        since: When they were made.
        **modes: The mode of each collector, by position.

    Returns:
        tuple[CollectorChoice, ...]: The choices.

    Raises:
        None
    """
    return tuple(CollectorChoice(fleet.collectors[p].id, m, since) for p, m in modes.items())


def ping(fleet: Fleet, device: object, position: str, icmp: IcmpState = IcmpState.REACHABLE,
         ago: float = 20) -> None:  # fmt: skip
    """Record a poll of Ping only, as the collector stores it: no SNMP, and flagged.

    Args:
        fleet: The stores.
        device: The device.
        position: The collector.
        icmp: What the ping saw.
        ago: Seconds before ``NOW``.

    Returns:
        None

    Raises:
        None
    """
    fleet.poll(device, ago=ago, icmp=icmp, snmp=None, position=position,  # ty: ignore
               reachability=ReachabilityStrategy.ICMP_ONLY, poll_quality=Quality.PING)  # fmt: skip


def hirdir_hears(fleet: Fleet, name: str) -> str | None:
    """Return the word that the report to hirdir has for a device.

    Args:
        fleet: The stores.
        name: The device.

    Returns:
        str | None: The word.

    Raises:
        StopIteration: If no such device is seen.
    """
    sights = fleet.queries().sights().devices
    return next(observed_status(s.found) for s in sights if s.device.name == name)


def test_mpos009_a_collector_that_is_off_has_no_part_in_the_state() -> None:
    """E.86 #1, #6: no "Reachable from" and no "degraded", from the moment of the choice on.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = two()
    now = NOW - timedelta(seconds=1)
    for name, chosen in (("before", ()), ("after", choices(fleet, now, east=OFF))):
        d = fleet.device(name, collector_choices=chosen, updated_at=NOW - timedelta(hours=1))
        fleet.poll(d, icmp=LOST, snmp=None, ago=20)  # East's last reading is still fresh
        fleet.poll(d, position="west", ago=30)

    before, after = row_of(fleet, "before"), row_of(fleet, "after")

    assert before.status.label == "Reachable from west only"
    assert (after.status.label, after.status.color) == ("OK", StatusColor.GREEN)
    assert after.collector.text == "west"
    assert (hirdir_hears(fleet, "before"), hirdir_hears(fleet, "after")) == ("degraded", "online")


def test_mpos009_the_list_of_positions_names_what_is_off() -> None:
    """E.86 #4: "Polled by west", "east: Off" without a verdict or an age, on every screen.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = two()
    d = fleet.device("d", collector_choices=choices(fleet, east=OFF))
    fleet.poll(d, icmp=LOST, snmp=None)
    fleet.poll(d, position="west")
    plain = fleet.device("plain")
    fleet.poll(plain)
    fleet.poll(plain, position="west")

    view, other = fleet.queries().device_detail("d"), fleet.queries().device_detail("plain")

    assert view is not None
    assert other is not None
    east, west = view.row.positions
    assert (east.position, east.status.label, east.status.color) == (
        "east",
        "Off",
        StatusColor.GRAY,
    )
    assert (east.age.value, east.age.reason) == (None, "Off: its readings do not count")
    assert (west.status.label, west.mode) == ("OK", ON)
    assert dict(view.facts)["Polled by"].text == "west"
    assert "Polled by" not in dict(other.facts)
    fleet.device("idle", own_admin_state=AdminState.DISABLED, poll_address="192.0.2.8",
                 collector_choices=choices(fleet, east=OFF))  # fmt: skip
    idle = fleet.queries().device_detail("idle")
    assert idle is not None
    assert idle.row.positions[0].status.label == "Off"
    assert "Polled by" not in dict(idle.facts)  # West polls no disabled device
    printed = [line.split() for line in render_detail(view).splitlines()]
    assert ["east", "Off"] in printed
    assert ["Polled", "by", "west"] in printed
    assert "positions east: Off · west: ✔ OK (28 s)" in summary_lines(view)
    fleet.device("off", poll_address="192.0.2.9")
    east_id = fleet.collectors["east"].id
    assert row_of(fleet, "plain", collector=east_id)
    with pytest.raises(LookupError):
        row_of(fleet, "d", collector=east_id)  # its old reading counts for no filter


def test_mpos009_off_everywhere_says_so_and_knows_nothing() -> None:
    """E.86 #1: no command allows it, but a node that was built again can lead to it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = two()
    d = fleet.device("d", collector_choices=choices(fleet, east=OFF, west=OFF))
    fleet.poll(d)
    row = row_of(fleet, "d")
    assert (row.status.row, row.status.label) == (3, "Unknown — Off at every collector")
    assert row.collector.reason == "Off at every collector"
    assert [p.status.label for p in row.positions] == ["Off", "Off"]


@pytest.mark.parametrize(
    ("west", "label"),
    [(IcmpState.REACHABLE, "OK"), (LOST, "Reachable from east only")],
)
def test_mpos009_ping_only_has_the_verdict_of_its_ping(west: IcmpState, label: str) -> None:
    """E.86 #2, #5: an SNMP fault of before the choice is gone at once, and East gives the figures.

    Args:
        west: What West's ping saw.
        label: The state.

    Returns:
        None

    Raises:
        None
    """
    fleet = two()
    d = fleet.device("d", collector_choices=choices(fleet, west=PING))
    port = fleet.interface(d, "Gi0/1")
    fleet.sample(port, ago=50)
    fleet.poll(d, ago=50)
    # West has not heard of the choice yet: its newest poll still asked by SNMP, and got nothing.
    fleet.poll(d, position="west", ago=5, icmp=west, snmp=SnmpState.TIMEOUT)

    view = fleet.queries().device_detail("d")

    assert view is not None
    assert view.row.status.label == label
    assert view.row.collector.text == "east"  # West's reading is newer
    assert view.row.snmp.text == "responding"
    assert view.interfaces[0].in_rate.value is not None
    west_line = view.row.positions[1]
    assert west_line.mode is PING
    assert f"Ping only, {west_line.status.icon} {west_line.status.label}" in render_detail(view)


def test_mpos009_a_green_ok_has_snmp_behind_it() -> None:
    """E.86 #3: "Ping: OK" while the collector that reads SNMP knows nothing of the device.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = two()
    stale = fleet.device("stale", collector_choices=choices(fleet, west=PING))
    fleet.poll(stale, ago=900)
    ping(fleet, stale, "west")
    # West was set to On just now, and its newest poll was still one of Ping only.
    turned = fleet.device("turned", poll_address="192.0.2.2",
                          collector_choices=choices(fleet, NOW, east=OFF, west=ON))  # fmt: skip
    ping(fleet, turned, "west")
    own = fleet.device("own", own_admin_state=AdminState.PING, poll_address="192.0.2.3",
                       collector_choices=choices(fleet, west=PING, east=OFF))  # fmt: skip
    ping(fleet, own, "west")

    assert row_of(fleet, "stale").status.label == "Ping: OK"
    assert row_of(fleet, "stale").collector.text == "west"
    assert row_of(fleet, "turned").status.label == "Ping: OK"
    assert row_of(fleet, "own").status.label == "Ping: OK"


@pytest.mark.parametrize("ago", [3 * 3600, None], ids=["stopped", "never read"])
def test_mpos009_a_fresh_ping_counts_more_than_an_old_reading(ago: float | None) -> None:
    """E.86 #5: East stopped and West's ping is lost, so the row says so, and not "0.0% (stale)".

    The ports are still East's: it is set to On, so they say why it gives nothing.

    Args:
        ago: Seconds since East's last reading.

    Returns:
        None

    Raises:
        None
    """
    fleet = two()
    d = fleet.device("d", collector_choices=choices(fleet, west=PING))
    port = fleet.interface(d, "Gi0/1")
    if ago is not None:
        fleet.sample(port, ago=ago)
        fleet.poll(d, ago=ago)
    ping(fleet, d, "west", LOST)

    view = fleet.queries().device_detail("d")

    assert view is not None
    row = view.row
    assert (row.status.label, row.collector.text) == ("Ping: Down", "west")
    assert (row.icmp.text, row.loss.value) == ("unreachable", 100)
    assert row.freshness.text == "fresh"
    (line,) = view.interfaces
    reasons = (line.in_rate.reason, line.link.reason)
    assert NOBODY not in reasons
    if ago is None:
        assert line.in_rate.reason == "no sample from east"
    else:
        assert "(stale)" in line.in_rate.text


def test_mpos009_ports_say_that_nobody_reads_them() -> None:
    """E.86 #5: West pings alone, so a port has no rate, for one reason in the words of the lists.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = two()
    d = fleet.device("d", collector_choices=choices(fleet, east=OFF, west=PING))
    fleet.interface(d, "Gi0/1")
    ping(fleet, d, "west")
    view = fleet.queries().device_detail("d")
    assert view is not None
    (line,) = view.interfaces
    assert line.link.reason == NOBODY
    for reading in (line.state, line.in_rate, line.errors, line.discards, line.age):
        assert (reading.reason, reading.value) == (NOBODY, None)
    assert view.row.status.label == "Ping: OK"


def test_mpos009_the_latency_of_a_device_leaves_out_what_is_off() -> None:
    """E.86 #1: a last ping without an answer is no "no answer" once its collector is Off.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = two()
    d = fleet.device("d", collector_choices=choices(fleet, east=OFF))
    fleet.poll(d, icmp=LOST, snmp=None)
    fleet.poll(d, position="west")
    overview = OverviewQueries(fleet.uow, fleet.telemetry, clock=fleet.clock)
    view = DelayQueries(overview.select, fleet.uow, fleet.telemetry).view(None, DelayRequest())
    assert [[p.position for p in r.positions] for r in view.rows] == [["west"]]
    assert (view.counts.no_answer, view.counts.no_reading) == (0, 0)


@pytest.mark.parametrize("then", [None, ON, OFF])
def test_mpos009_ping_only_says_nothing_of_snmp_in_the_events(then: CollectorMode | None) -> None:
    """E.86 #6: its pings count for a device that is known by SNMP elsewhere, also afterwards.

    Args:
        then: What a person chose for West 10 minutes ago, after Ping only.

    Returns:
        None

    Raises:
        None
    """
    fleet = two()
    since = NOW - (timedelta(hours=2) if then is None else timedelta(minutes=10))
    d = fleet.device("d", reachability=ReachabilityStrategy.SNMP_ONLY,
                     collector_choices=choices(fleet, since, west=then or PING,
                                               east=OFF))  # fmt: skip
    for minute in range(60, 0 if then is None else 10, -1):
        ping(fleet, d, "west", LOST if 20 <= minute <= 30 else IcmpState.REACHABLE, ago=60 * minute)
    assert told(feed(fleet, "device_state")) == [
        ("d", 19, "came back after 11 min"),
        ("d", 30, "went down: no answer to west"),
    ]


def test_mpos009_a_collector_knows_nothing_from_the_moment_it_is_off() -> None:
    """E.86 #8: its last answer doesn't hide for another 150 s that East never got one.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = two()
    since = NOW - timedelta(minutes=30, seconds=10)
    d = fleet.device("d", collector_choices=choices(fleet, since, west=OFF))
    polls(fleet, d, range(60, 0, -1), lost=range(60, 0, -1))
    polls(fleet, d, range(60, 28, -1), position="west")  # it hears of the choice later
    (event,) = feed(fleet, "device_state").rows
    assert event.at == since
    assert event.text == "went down: no answer to east"
    assert row_of(fleet, "d").status.label == "Down"
