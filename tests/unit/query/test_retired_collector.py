"""What the pages show of a retired collector: nothing now, and its line of before (MPOS-012, E.89).

Requirement and test IDs: MPOS-012, MPOS-008 (never joined), MPOS-007, E.87 #4.

Dependencies:
    pytest; the fleets of the query tests.

Example:
    $ uv run pytest tests/unit/query/test_retired_collector.py
"""

from datetime import datetime, timedelta
from uuid import UUID

import pytest

from tests.contract import contract_samples as samples
from tests.unit.query.choice_testkit import EAST, choices, seen
from tests.unit.query.query_testkit import NOW, Fleet
from vakr.domain.catalog import Collector
from vakr.domain.collector_choice import CollectorMode, chosen
from vakr.domain.collector_retirement import restored, retired
from vakr.domain.enums import IcmpState, SnmpState
from vakr.domain.ids import CollectorId
from vakr.domain.interfaces import Interface
from vakr.domain.inventory import Device
from vakr.inventory.reads import all_collectors
from vakr.query import DeviceListRequest, QuerySettings
from vakr.query.history import HistoryQueries
from vakr.query.history_requests import GraphRequest, TimeRange
from vakr.query.overview import OverviewQueries
from vakr.query.page_basis import PageBasis

OFF, PING, ON = CollectorMode.OFF, CollectorMode.PING, CollectorMode.ON
WEST_NODE = QuerySettings(timezone="UTC", local_collector="west")
UNKNOWN = QuerySettings(timezone="UTC", local_collector="")


def ago(minutes: float) -> datetime:
    """Return a time before ``NOW``.

    Args:
        minutes: How long before.

    Returns:
        datetime: The time.

    Raises:
        None
    """
    return NOW - timedelta(minutes=minutes)


def retire(fleet: Fleet, position: str, minutes: float = 0) -> Collector:
    """Retire a collector.

    Args:
        fleet: The fleet; its table of collectors gets the new record.
        position: The collector.
        minutes: How long before ``NOW``.

    Returns:
        Collector: The retired record.

    Raises:
        None
    """
    at = ago(minutes)
    with fleet.uow() as uow:
        was = fleet.collectors[position]
        taken = {c.name for c in all_collectors(uow)}
        gone = uow.collectors.update(retired(was, at, at.date(), taken), writer=was.managed_by)
        uow.commit()
    return gone


def hour(back: float = 60, until: float = 0) -> GraphRequest:
    """Ask for a window.

    Args:
        back: Its start, in minutes before ``NOW``.
        until: Its end.

    Returns:
        GraphRequest: The request.

    Raises:
        None
    """
    return GraphRequest(TimeRange(None, ago(back), ago(until)))


def lines(
    fleet: Fleet, port: Interface, settings: QuerySettings = EAST,
    request: GraphRequest | None = None,
) -> list[tuple[CollectorId, int, int]]:  # fmt: skip
    """Say what each inbound line of a port's graph has.

    Args:
        fleet: The fleet.
        port: The port.
        settings: The node.
        request: The window; the last hour when ``None``.

    Returns:
        list[tuple[CollectorId, int, int]]: The collector, and the first and the last minute
        before ``NOW`` with a value.

    Raises:
        AssertionError: If there is no graph, or a false gap.
    """
    history = HistoryQueries(fleet.uow, fleet.telemetry, settings, fleet.clock)
    view = history.interface_graph(port.id, request=request or hour())
    assert view is not None
    found = []
    for s in view.series:
        if s.metric != "in_bps":
            continue
        assert s.label == f"Inbound ({s.position})"
        at = [round((NOW - p.t).total_seconds() / 60) for p in s.points if p.value is not None]
        found.append((s.collector_id, max(at), min(at)))
    return found


def port_of(fleet: Fleet, device: Device) -> Interface:
    """Add a port of 1 Gbit/s.

    Args:
        fleet: The fleet.
        device: Its device.

    Returns:
        Interface: The port.

    Raises:
        None
    """
    return fleet.interface(device, "Gi1", if_type=6, if_high_speed=1000)


def test_mpos012_it_has_no_part_in_the_state_the_lists_the_delay_or_the_health() -> None:
    """MPOS-012, MPOS-007: at once, though its last reading is fresh; no page names it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    west = fleet.collectors["west"].id
    both = fleet.device("both")
    fleet.device("set", poll_address="192.0.2.2", collector_choices=chosen((), west, OFF, NOW))
    for position in ("east", "west"):
        fleet.health(position=position)
    fleet.poll(both)
    fleet.poll(both, position="west", icmp=IcmpState.UNREACHABLE, snmp=SnmpState.TIMEOUT)

    def told() -> tuple[str, list[str], list[str], int]:
        """Read the list of devices.

        Args:
            None

        Returns:
            tuple[str, list[str], list[str], int]: The state of the device, its positions, the
            collectors of the health, and how many devices are not On everywhere.

        Raises:
            None
        """
        view = fleet.queries().device_list(DeviceListRequest())
        row = next(r for r in view.rows if r.name == "both")
        few = fleet.queries().device_list(DeviceListRequest(not_on_everywhere=True)).total
        return (row.status.label, [p.position for p in row.positions],
                [c.position for c in view.health.collectors], few)  # fmt: skip

    assert told() == ("Reachable from east only", ["east", "west"], ["east", "west"], 1)
    retire(fleet, "west")
    label, *rest = told()
    assert ("only" in label, rest) == (False, [["east"], ["east"], 0])
    page = fleet.queries().device_detail("both")
    assert page is not None
    assert [p.position for p in page.row.positions] == ["east"]
    sights = fleet.queries().sights()
    assert "only" not in sights.devices[0].found.status.label
    overview = OverviewQueries(fleet.uow, fleet.telemetry, EAST, fleet.clock)
    basis = PageBasis(overview, None, None)
    assert [c.position for c in basis.standing.collectors] == ["east"]  # the custom pages


@pytest.mark.parametrize(
    ("settings", "west_first"), [(EAST, True), (UNKNOWN, False)], ids=["a choice", "own unknown"]
)
def test_mpos012_its_line_ends_when_it_was_retired(
    settings: QuerySettings, west_first: bool
) -> None:
    """MPOS-012, E.87 #4: what it sent after that is stored, and no graph has it.

    Args:
        settings: The node.
        west_first: West read it alone until the choice, 30 minutes ago.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    east, west = fleet.collectors["east"].id, fleet.collectors["west"].id
    moved = chosen(choices(fleet, east=OFF), east, ON, ago(30))
    port = port_of(fleet, fleet.device("sw", collector_choices=moved if west_first else ()))
    for position in ("east", "west"):
        seen(fleet, port, position, 100e6, range(60, 0, -1))
    retire(fleet, "west", 20)
    found = lines(fleet, port, settings)
    until = {c: (first, last) for c, first, last in found}
    assert until[east] == ((30, 1) if west_first else (60, 1))
    assert until[west][0] == 60
    assert until[west][1] in ((30, 31) if west_first else (20, 21))
    assert [c for c, _, _ in lines(fleet, port, settings, hour(15))] == [east]  # after it
    asked = GraphRequest(TimeRange(None, ago(60), NOW), collector_id=west)
    ((_, first, last),) = lines(fleet, port, settings, asked)  # a person may still look at it
    assert (first, last in (20, 21)) == (60, True)


@pytest.mark.parametrize("settings", [EAST, WEST_NODE], ids=["east", "west"])
def test_mpos012_a_new_collector_of_its_position_has_a_line_of_its_own(
    settings: QuerySettings,
) -> None:
    """MPOS-012, MPOS-008: the node was built again; on both nodes two lines, each with its ID.

    Args:
        settings: The node.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east",))
    old, new = made(900, "west"), made(25, "west")
    fleet.collectors["west"] = fleet.add("collectors", old)
    port = port_of(fleet, fleet.device("sw", collector_choices=choices(fleet, east=OFF)))
    seen(fleet, port, "west", 100e6, range(60, 40, -1))
    retire(fleet, "west", 30)
    fleet.collectors["west"] = fleet.add("collectors", new)
    seen(fleet, port, "west", 200e6, range(24, 0, -1))
    assert lines(fleet, port, settings) == [(new.id, 24, 1), (old.id, 60, 41)]
    assert lines(fleet, port, settings, hour(20)) == [(new.id, 20, 1)]


def test_mpos012_the_ping_of_a_device_has_its_line_until_then() -> None:
    """MPOS-012, MPOS-T04: each position has its own line; one that is gone ends, without a gap.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    device = fleet.device("sw")
    for position in ("east", "west"):
        for minute in range(60, 0, -1):
            fleet.poll(device, ago=60 * minute, position=position)
    retire(fleet, "west", 20)
    history = HistoryQueries(fleet.uow, fleet.telemetry, EAST, fleet.clock)
    view = history.device_latency(device.id, hour())
    assert view is not None
    last = {p.position: max(q.t for q in p.median.points if q.value is not None)
            for p in view.positions}  # fmt: skip
    assert last == {"east": ago(1), "west": ago(21)}
    assert [m for p in view.positions for m in p.median.markers if m.kind == "gap"] == []
    later = history.device_latency(device.id, hour(15))
    assert later is not None
    assert [p.position for p in later.positions] == ["east"]


def made(minutes: float, name: str) -> Collector:
    """Return a collector whose ID has the time at which it was made.

    Args:
        minutes: How long before ``NOW``.
        name: Its name and position.

    Returns:
        Collector: The record.

    Raises:
        None
    """
    key = int(ago(minutes).timestamp() * 1000) << 80 | 7 << 76 | 2 << 62 | 1
    return samples.collector(name, id=CollectorId(UUID(int=key)))


def test_mpos012_a_new_collector_at_another_position_hides_no_line() -> None:
    """MPOS-012, E.89 #5: its position sorts before the old one's, and it is On for every device.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east",))
    old = fleet.collectors["west"] = fleet.add("collectors", made(900, "west"))
    port = port_of(fleet, fleet.device("sw", collector_choices=choices(fleet, east=OFF)))
    seen(fleet, port, "west", 100e6, range(60, 30, -1))
    retire(fleet, "west", 30)
    new = fleet.collectors["central"] = fleet.add("collectors", made(25, "central"))
    seen(fleet, port, "central", 200e6, range(24, 0, -1))
    assert lines(fleet, port) == [(new.id, 24, 1), (old.id, 60, 31)]


@pytest.mark.parametrize("settings", [EAST, WEST_NODE], ids=["east", "west"])
def test_mpos012_after_a_swap_back_each_has_the_time_in_which_it_read(
    settings: QuerySettings,
) -> None:
    """MPOS-012, E.89 #5: the new West is retired, and the old one is restored.

    Args:
        settings: The node.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east",))
    old = fleet.collectors["west"] = fleet.add("collectors", made(900, "west"))
    port = port_of(fleet, fleet.device("sw", collector_choices=choices(fleet, east=OFF)))
    seen(fleet, port, "west", 100e6, range(60, 40, -1))
    gone = retire(fleet, "west", 40)
    new = fleet.collectors["west"] = fleet.add("collectors", made(39.5, "west"))
    seen(fleet, port, "west", 200e6, range(39, 20, -1))
    retire(fleet, "west", 20)
    with fleet.uow() as uow:
        uow.collectors.update(restored(gone), writer=gone.managed_by)
        uow.commit()
    fleet.collectors["west"] = old
    seen(fleet, port, "west", 100e6, range(15, 0, -1))
    assert lines(fleet, port, settings) == [(old.id, 15, 1), (new.id, 39, 21), (old.id, 60, 41)]
