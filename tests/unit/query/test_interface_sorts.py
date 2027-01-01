"""The orders that put the watched ports that are down first, and one state (E.59 #7, #8).

Requirement and test IDs: UI-006 and E.42 #4 (the priority order stays under it), API-005
(totals and pages), invariant 2 (a port that nobody knows is Unknown, never Down).

Dependencies:
    pytest; tests.unit.query.history_testkit.

Example:
    $ uv run pytest tests/unit/query/test_interface_sorts.py
"""

from collections.abc import Sequence
from dataclasses import replace
from datetime import timedelta
from typing import Any
from unittest.mock import Mock, patch

import pytest

from tests.contract import contract_samples as samples
from tests.unit.query.history_testkit import UTC_SETTINGS, catalog
from tests.unit.query.query_testkit import NOW, Fleet
from vakr.domain.enums import IfAdminStatus, IfOperStatus, InterestClass, InterfaceLifecycle
from vakr.domain.errors import StorageError
from vakr.domain.ids import InterfaceId
from vakr.domain.interfaces import Interface, InterfaceAnnotation
from vakr.logic.link_state import LinkLevel, LinkWord
from vakr.ports.telemetry import TelemetryBackend
from vakr.ports.telemetry.query import PortRates
from vakr.query.catalog import CatalogQueries
from vakr.query.catalog_index import CatalogIndex
from vakr.query.catalog_order import InterfaceListRequest
from vakr.query.catalog_scope import InterfaceScope
from vakr.query.catalog_views import InterfaceListRow
from vakr.query.detail_views import LinkView
from vakr.query.interface_links import NEVER_ANSWERED, NO_ANSWER
from vakr.query.interface_links import unknown as nobody_knows
from vakr.query.interface_reads import PortsRead, RowReader
from vakr.query.interface_sorts import Cut, InterfaceSort, ordered
from vakr.query.list_reader import list_rows
from vakr.query.read_by import ReadBy
from vakr.query.views import Reading

UP = LinkView(LinkWord.UP, LinkLevel.GOOD, None, NOW, None)


def _down(level: LinkLevel, hours: float | None) -> LinkView:
    """Return the state of a port that lost its link.

    Args:
        level: How much it matters.
        hours: How long ago it last carried traffic, if that is known.

    Returns:
        LinkView: ``Down``.

    Raises:
        None
    """
    at = None if hours is None else NOW - timedelta(hours=hours)
    return LinkView(LinkWord.DOWN, level, at, at, None)


LINKS = {
    "Gi0/0/1": UP,
    "Gi0/0/2": _down(LinkLevel.ATTENTION, 60),
    "Gi0/0/3": _down(LinkLevel.ERROR, 0.5),
    "Gi0/0/4": _down(LinkLevel.NEUTRAL, None),
    "Gi0/0/5": _down(LinkLevel.WARNING, 5),
    "Gi1/0/1": UP,
    "Gi1/0/2": _down(LinkLevel.NONE, 0.1),
}
"""Each port's state. The ports of slot 0 are watched, and those of slot 1 are not."""

USE = {"Gi0/0/1": 40.0, "Gi0/0/2": 99.0, "Gi0/0/4": 60.0, "Gi1/0/1": 90.0}
"""Each port's outbound use in percent, where it is known."""


def _fleet() -> Fleet:
    """Build one device with five Primary ports and two that nobody watches.

    Args:
        None

    Returns:
        Fleet: The fleet.

    Raises:
        None
    """
    fleet = Fleet()
    core = fleet.device("core1")
    for name in LINKS:
        primary = name.startswith("Gi0/")
        note = InterfaceAnnotation(interest=InterestClass.PRIMARY if primary else None)
        fleet.interface(core, name, if_type=6, if_high_speed=1000, annotation=note)
    return fleet


def _reader(fleet: Fleet, asked: list[int], links: dict[str, LinkView]) -> RowReader:
    """Return a row reader that gives each port its state and the use of ``USE``.

    Args:
        fleet: The fleet.
        asked: Gets how many rows each read asked for.
        links: Each port's state, by name.

    Returns:
        RowReader: The reader.

    Raises:
        None
    """
    real = list_rows(None, ReadBy(fleet.collectors["east"]), NOW, UTC_SETTINGS)

    def read(index: CatalogIndex, interfaces: Sequence[Interface]) -> tuple[PortsRead, Reading]:
        """Read ports, each with its state from ``links`` and its use from ``USE``.

        Args:
            index: The inventory.
            interfaces: The interfaces.

        Returns:
            tuple: The ports, and the telemetry reading.

        Raises:
            None
        """
        asked.append(len(interfaces))
        ports, telemetry = real(index, interfaces)

        def row(interface: Interface) -> InterfaceListRow:
            """Build one row.

            Args:
                interface: The port.

            Returns:
                InterfaceListRow: Its row.

            Raises:
                None
            """
            r = ports.row(interface)
            return replace(r, current=replace(r.current, link=links[r.ref.name]))

        # Every port has 1 Gb/s, so one percent of it is 10 Mb/s.
        samples = {i.id: Mock(observation=Mock(in_bps=None, out_bps=USE[i.if_name] * 1e7))
                   for i in interfaces if i.if_name in USE}  # fmt: skip
        states = {i.id: links[i.if_name] for i in interfaces}
        return Mock(samples=samples, links=states, row=row), telemetry

    def rates(interfaces: Sequence[Interface]) -> tuple[dict[InterfaceId, PortRates], Reading]:
        """Give the rates of ``USE``.

        Args:
            interfaces: The interfaces.

        Returns:
            tuple: The rates, and the telemetry reading.

        Raises:
            None
        """
        found: dict[InterfaceId, PortRates] = {
            i.id: (None, USE[i.if_name] * 1e7) for i in interfaces if i.if_name in USE
        }
        return found, Reading("ok", "ok")

    return Mock(side_effect=read, rates=rates)


def _names(
    cut: Cut, asked: list[int] | None = None, links: dict[str, LinkView] | None = None
) -> tuple[list[str], int]:
    """Return the names on one page, and how many interfaces there are in all.

    Args:
        cut: The state, the order, and the page.
        asked: Gets how many rows each read asked for.
        links: Each port's state, by name; ``LINKS`` when ``None``.

    Returns:
        tuple: Names in order, and the total.

    Raises:
        None
    """
    fleet = _fleet()
    index = catalog(fleet).inventory()
    reader = _reader(fleet, asked if asked is not None else [], links or LINKS)
    listed = ordered(index, index.interfaces, cut, reader)
    return [r.ref.name for r in listed.rows], listed.total


def test_e59_a_watched_port_that_is_down_comes_first_newest_traffic_first() -> None:
    """E.59 #7, UI-006: red, orange, amber, then every other port in the priority order.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    asked: list[int] = []
    names, total = _names(Cut(InterfaceSort.ATTENTION, 0, 100), asked)
    concerns, rest = ["Gi0/0/3", "Gi0/0/5", "Gi0/0/2"], ["Gi0/0/1", "Gi0/0/4", "Gi1/0/1", "Gi1/0/2"]
    assert (names, total) == (concerns + rest, 7)
    # One read has the watched ports, which it orders by, and what else the page can show.
    assert asked == [7]
    asked.clear()
    assert _names(Cut(InterfaceSort.ATTENTION, 1, 1), asked)[0] == ["Gi0/0/5"]
    assert asked == [5]
    assert _names(Cut(InterfaceSort.ATTENTION, 2, 2)) == (["Gi0/0/2", "Gi0/0/1"], 7)
    assert _names(Cut(InterfaceSort.PRIORITY, 0, 100))[0] == sorted(LINKS)


def test_e59_circuits_that_are_down_stand_above_the_fullest() -> None:
    """E.59 #8, DASH-002: down by the newest traffic, whatever the use, then by use, unknown last.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    order = InterfaceSort.ATTENTION_UTILIZATION
    down = ["Gi0/0/3", "Gi0/0/5", "Gi0/0/2"]
    # Grey and unwatched ports that are down are no concern: they stand by their use.
    by_use = ["Gi1/0/1", "Gi0/0/4", "Gi0/0/1", "Gi1/0/2"]
    assert _names(Cut(order, 0, 100)) == (down + by_use, 7)
    assert _names(Cut(order, 2, 2)) == (["Gi0/0/2", "Gi1/0/1"], 7)
    # The plain order by use does not look at the state.
    plain = _names(Cut(InterfaceSort.UTILIZATION, 0, 4))[0]
    assert plain == ["Gi0/0/2", "Gi1/0/1", "Gi0/0/4", "Gi0/0/1"]


def test_e59_a_circuit_of_a_silent_device_stands_after_those_that_are_down() -> None:
    """E.59 #8, invariant 2: no answer from the device is not down, and it is not last either.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    an_hour_ago = NOW - timedelta(hours=1)
    links = LINKS | {
        "Gi0/0/1": nobody_knows(f"{NO_ANSWER}; the last one was 9 min ago", an_hour_ago),
        "Gi1/0/2": nobody_knows(NEVER_ANSWERED),
        "Gi0/0/4": nobody_knows(f"{NO_ANSWER}; the last one was 5 min ago", NOW),
        "Gi1/0/1": nobody_knows("collector east is degraded"),
    }
    names, _ = _names(Cut(InterfaceSort.ATTENTION_UTILIZATION, 0, 100), links=links)
    silent = ["Gi0/0/4", "Gi0/0/1", "Gi1/0/2"]
    # A collector in trouble says nothing of the device: that circuit stands by its use.
    assert names == ["Gi0/0/3", "Gi0/0/5", "Gi0/0/2", *silent, "Gi1/0/1"]
    # The page of interfaces lifts only what is down: one silent switch would fill it.
    first = _names(Cut(InterfaceSort.ATTENTION, 0, 4), links=links)[0]
    assert first == ["Gi0/0/3", "Gi0/0/5", "Gi0/0/2", "Gi0/0/1"]


def test_e59_a_lost_sites_circuit_from_the_stored_samples() -> None:
    """E.59 #8: the far router stopped answering, so its circuit stands above the fullest.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    note = InterfaceAnnotation(is_wan_circuit=True)
    up: dict[str, Any] = {"admin_status": IfAdminStatus.UP, "oper_status": IfOperStatus.UP}
    for name, ago in (("core1", 30), ("far1", 540)):
        device = fleet.device(name)
        fleet.poll(device, ago=ago)
        port = fleet.interface(device, "Gi1", if_type=6, if_high_speed=1000, annotation=note)
        fleet.sample(port, ago=ago, in_bps=9e8, **up)
    wan = InterfaceScope(wan_only=True)
    order = InterfaceSort.ATTENTION_UTILIZATION
    rows = catalog(fleet).interface_list(InterfaceListRequest(scope=wan, sort=order)).rows
    told = [(r.ref.device, r.current.link.word.value) for r in rows]
    assert told == [("far1", "Unknown"), ("core1", "Up")]


def test_e59_one_state_keeps_its_ports_and_counts_them() -> None:
    """E.59 #7, API-005: the total and the pages are those of the state asked for.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    down = ["Gi0/0/3", "Gi0/0/5", "Gi0/0/2", "Gi0/0/4", "Gi1/0/2"]
    assert _names(Cut(InterfaceSort.ATTENTION, 0, 100, LinkWord.DOWN)) == (down, 5)
    assert _names(Cut(InterfaceSort.ATTENTION, 3, 2, LinkWord.DOWN)) == (down[3:], 5)
    assert _names(Cut(InterfaceSort.NAME, 0, 100, LinkWord.UP)) == (["Gi0/0/1", "Gi1/0/1"], 2)
    assert _names(Cut(InterfaceSort.TRAFFIC, 0, 100, LinkWord.ADMIN_DOWN)) == ([], 0)


def test_e59_the_list_takes_the_state_from_the_stored_samples() -> None:
    """E.59 #7, invariant 2: a sample that is not up/up is Down; with no sample it is Unknown.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = _fleet()
    service = catalog(fleet)
    index = service.inventory()
    lost = next(i for i in index.interfaces if i.if_name == "Gi0/0/4")
    fleet.sample(lost, in_bps=5e6, admin_status=IfAdminStatus.UP, oper_status=IfOperStatus.DOWN)
    first = service.interface_list(InterfaceListRequest(sort=InterfaceSort.ATTENTION)).rows[0]
    assert (first.ref.name, first.current.link.word) == ("Gi0/0/4", LinkWord.DOWN)
    down = service.interface_list(InterfaceListRequest(state=LinkWord.DOWN))
    assert ([r.ref.name for r in down.rows], down.total) == (["Gi0/0/4"], 1)
    rest = service.interface_list(InterfaceListRequest(state=LinkWord.UNKNOWN))
    assert (rest.total, rest.next_offset) == (6, None)
    assert (down.unknown, service.interface_list().unknown) == (6, None)


@pytest.mark.parametrize("store", ["none", "unreadable"])
def test_e59_lost_telemetry_never_looks_like_no_port_is_down(store: str) -> None:
    """E.59 #7, UI-014, invariant 2: the empty list says why, and how many ports nobody knows.

    Args:
        store: No telemetry store, or one that cannot be read.

    Returns:
        None

    Raises:
        None
    """

    def unreadable() -> TelemetryBackend:
        """Fail as a store on a lost disk does.

        Args:
            None

        Returns:
            TelemetryBackend: Never.

        Raises:
            StorageError: Always.
        """
        raise StorageError("disk I/O error", retryable=False)

    fleet = _fleet()
    opened = None if store == "none" else unreadable
    service = CatalogQueries(fleet.uow, opened, UTC_SETTINGS, fleet.clock)
    for state in (LinkWord.DOWN, LinkWord.UP):
        view = service.interface_list(InterfaceListRequest(state=state))
        assert (view.rows, view.total, view.unknown) == ((), 0, 7)
        assert view.telemetry.value == "unavailable"
        assert view.telemetry.reason
    known = service.interface_list(InterfaceListRequest(state=LinkWord.UNKNOWN))
    assert (known.total, known.telemetry.value) == (7, "unavailable")
    # The pages cut a reason that begins so to "telemetry unavailable" in a row (E.59 #17).
    begins = {"none": "no telemetry database", "unreadable": "telemetry unreadable: "}[store]
    assert (known.rows[0].current.link.reason or "").startswith(begins)
    assert known.telemetry.reason == known.rows[0].current.link.reason


def test_e59_a_request_reads_no_port_and_no_device_twice() -> None:
    """E.59 #7, E.61 #25, 12.9: one read of all ports, whatever the order and the state.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    for state, reads in ((None, [7]), (LinkWord.DOWN, [7])):
        asked: list[int] = []
        _names(Cut(InterfaceSort.ATTENTION, 0, 100, state), asked)
        assert asked == reads, state
    asked = []
    _names(Cut(InterfaceSort.UTILIZATION, 0, 2, LinkWord.UP), asked)
    assert asked == [7]
    fleet = _fleet()
    opened = Mock(side_effect=fleet.telemetry)
    states = Mock(wraps=fleet.telemetry().current.interface_states_of)
    service = CatalogQueries(fleet.uow, opened, UTC_SETTINGS, fleet.clock)
    with patch.object(type(fleet.telemetry().current), "interface_states_of", states):
        service.interface_list(InterfaceListRequest(sort=InterfaceSort.ATTENTION))
    assert states.call_count == 1


def test_e59_more_than_500_ports_that_are_down_are_all_found() -> None:
    """E.59 #7, E.56 #12: no bound of a read cuts the ports of one state.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    east = fleet.collectors["east"].id
    device = fleet.device("core1")
    fleet.poll(device)
    since = NOW - timedelta(minutes=10)
    for n in range(620):
        port = fleet.interface(device, f"Gi1/0/{n}", lifecycle=InterfaceLifecycle.INACTIVE,
                               inactive_since=since)  # fmt: skip
        fleet.write(samples.status(device.id, port.id, east, since, baseline=False,
                                   admin_status=IfAdminStatus.UP))  # fmt: skip
    service = catalog(fleet)
    down = service.interface_list(InterfaceListRequest(state=LinkWord.DOWN, limit=500))
    assert (down.total, len(down.rows), down.unknown) == (620, 500, 0)
