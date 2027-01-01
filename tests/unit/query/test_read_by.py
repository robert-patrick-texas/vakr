"""Lists, rankings and pages take each device from the collector that reads it (E.87).

Requirement and test IDs: MPOS-008, MPOS-009, MPOS-006, UI-004, DASH-003, DASH-004, and the
limits of E.87 on the number of reads.

Dependencies:
    pytest; tests.unit.query.choice_testkit, page_testkit.

Example:
    $ uv run pytest tests/unit/query/test_read_by.py
"""

from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest

from tests.unit.query.choice_testkit import EAST, Counted, choices, seen, two_sites
from tests.unit.query.query_testkit import Fleet
from vakr.domain.collector_choice import CollectorMode
from vakr.domain.dashboard_kinds import SectionKind, Which
from vakr.domain.dashboard_sections import Section, make_section
from vakr.domain.interfaces import Interface
from vakr.domain.inventory import Device
from vakr.domain.ownership import API_MANAGED
from vakr.logic.link_state import LinkWord
from vakr.query import OverviewQueries
from vakr.query.catalog_order import InterfaceListRequest
from vakr.query.history import HistoryQueries
from vakr.query.history_requests import GraphKind, GraphRequest
from vakr.query.interface_sorts import InterfaceSort
from vakr.query.page_basis import PageBasis
from vakr.query.page_sections import section_view
from vakr.query.ranking_views import RankingRequest
from vakr.query.read_by import NOBODY

OFF, PING, ON = CollectorMode.OFF, CollectorMode.PING, CollectorMode.ON
type Work = Callable[[OverviewQueries, HistoryQueries, list[Any]], Any]


def _overview(fleet: Fleet, **settings: Any) -> OverviewQueries:
    """Return the services of the node East.

    Args:
        fleet: The fleet.
        **settings: ``telemetry`` in place of the fleet's own.

    Returns:
        OverviewQueries: The services.

    Raises:
        None
    """
    return OverviewQueries(fleet.uow, settings.get("telemetry", fleet.telemetry), EAST, fleet.clock)


def test_mpos008_a_list_has_each_device_from_the_collector_that_reads_it() -> None:
    """E.87 #2: on East the two devices of West have West's figures, in every order, and say so.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, _ = two_sites(many=6)
    catalog = _overview(fleet).catalog
    view = catalog.interface_list(InterfaceListRequest(sort=InterfaceSort.TRAFFIC))
    shown = [(r.ref.device, r.position, r.current.in_rate.value) for r in view.rows]
    assert shown == [
        ("sw1", "west", 501e6), ("sw0", "west", 500e6), ("sw5", None, 105e6), ("sw4", None, 104e6),
        ("sw3", None, 103e6), ("sw2", None, 102e6)]  # fmt: skip
    assert (view.position, view.telemetry.value) == ("east", "ok")
    for sort in InterfaceSort:
        rows = catalog.interface_list(InterfaceListRequest(sort=sort)).rows
        assert {(r.ref.device, r.position, r.current.in_rate.value) for r in rows} == set(shown)
    up = catalog.interface_list(InterfaceListRequest(state=LinkWord.UP))
    assert (up.total, up.unknown) == (6, 0)


def test_mpos009_who_asks_for_one_collector_gets_that_one_alone() -> None:
    """E.87 #1: East asked for has nothing of a device that it does not read, and West has all.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, _ = two_sites(many=4)
    catalog = _overview(fleet).catalog
    asked = {p: catalog.interface_list(InterfaceListRequest(collector_id=c.id)).rows
             for p, c in fleet.collectors.items()}  # fmt: skip
    assert {r.position for rows in asked.values() for r in rows} == {None}
    assert [r.current.in_rate.value for r in asked["east"]] == [None, None, 102e6, 103e6]
    assert [r.current.in_rate.value for r in asked["west"]] == [500e6, 501e6, 502e6, 503e6]


def test_mpos009_a_device_that_nobody_reads_by_snmp_has_no_figure_and_the_reason() -> None:
    """E.83 #4: Ping only at both collectors is no fault of the telemetry, and never 0.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    device = fleet.device("sw", collector_choices=choices(fleet, east=PING, west=PING))
    port = fleet.interface(device, "Gi1", if_type=6, if_high_speed=1000)
    seen(fleet, port, "east", 1e6, range(15, 0, -1))  # from before the choice
    services = _overview(fleet)
    for sort in (InterfaceSort.PRIORITY, InterfaceSort.UTILIZATION):
        view = services.catalog.interface_list(InterfaceListRequest(sort=sort))
        (row,) = view.rows
        assert (row.position, row.current.in_rate.value, view.telemetry.value) == (None, None, "ok")
        assert (row.current.link.word, row.current.link.reason) == (LinkWord.UNKNOWN, NOBODY)
    (left_out,) = services.rankings.top_utilization().excluded
    assert left_out.reason == NOBODY


def test_mpos006_trouble_of_west_is_told_as_such() -> None:
    """MPOS-006: West stands still, or the pull does; its device is then not known, never down.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    device = fleet.device("sw", collector_choices=choices(fleet, east=OFF))
    port = fleet.interface(device, "Gi1", if_type=6, if_high_speed=1000)
    seen(fleet, port, "west", 1e6, range(60, 30, -1))
    fleet.health()
    fleet.health(position="west", ago=1800)
    (row,) = _overview(fleet).catalog.interface_list().rows
    assert row.current.link.word is LinkWord.UNKNOWN
    assert "collector west is unavailable" in str(row.current.link.reason)


def test_dash003_dash004_a_ranking_ranks_each_device_by_its_own_collector() -> None:
    """E.87 #3: West's devices rank beside East's, once each, with their own drops and words.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, _ = two_sites(many=5)
    silent = fleet.device("sw9", collector_choices=choices(fleet, east=OFF))
    fleet.interface(silent, "Gi1/0/1", if_type=6, if_high_speed=1000)
    rankings = _overview(fleet).rankings
    use = rankings.top_utilization()
    assert [(r.interface.device, r.position, r.in_p95_pct) for r in use.rows] == [
        ("sw1", "west", 50.1), ("sw0", "west", 50.0), ("sw4", None, 10.4), ("sw3", None, 10.3),
        ("sw2", None, 10.2)]  # fmt: skip
    assert [(e.interface.device, e.reason) for e in use.excluded] == [
        ("sw9", "no samples from west in the window")]  # fmt: skip
    errors = rankings.top_errors()
    assert {(r.interface.device, r.position, r.errors) for r in errors.rows} == {
        ("sw0", "west", 15), ("sw1", "west", 15), ("sw2", None, 15), ("sw3", None, 15),
        ("sw4", None, 15)}  # fmt: skip
    # The same collector, asked for, is another answer than nobody's choice.
    east = RankingRequest(collector_id=fleet.collectors["east"].id)
    assert {r.interface.device for r in rankings.top_utilization(east).rows} == {
        "sw2", "sw3", "sw4"}  # fmt: skip
    assert rankings.top_utilization().rows == use.rows


def test_mpos009_a_changed_choice_changes_the_next_ranking() -> None:
    """E.87 #3: a kept scan does not outlive the choice that it was made for.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, ports = two_sites(few=0, many=3)
    rankings = _overview(fleet).rankings
    assert {r.position for r in rankings.top_utilization().rows} == {None}
    with fleet.uow() as uow:
        changed = replace(_device(fleet, ports["sw1"]), collector_choices=choices(fleet, east=OFF))
        uow.devices.update(changed, writer=API_MANAGED)
        uow.commit()
    top = rankings.top_utilization().rows[0]
    assert (top.interface.device, top.position, top.in_p95_pct) == ("sw1", "west", 50.1)


def _asks() -> dict[str, Work]:
    """Return the answers whose reads are counted.

    Args:
        None

    Returns:
        dict[str, Work]: By name.

    Raises:
        None
    """
    found: dict[str, Work] = {
        f"list by {s.value}": lambda o, _h, _i, s=s: o.catalog.interface_list(
            InterfaceListRequest(sort=s, limit=10))
        for s in InterfaceSort
    }  # fmt: skip
    return found | {
        "the ports that are up": lambda o, _h, _i: o.catalog.interface_list(
            InterfaceListRequest(state=LinkWord.UP)),
        "top use": lambda o, _h, _i: o.rankings.top_utilization(),
        "top errors": lambda o, _h, _i: o.rankings.top_errors(),
        "overview": lambda o, _h, _i: o.overview(),
        "six graphs": lambda _o, h, ids: h.sets.graphs(ids, GraphKind.TRAFFIC, GraphRequest(),
                                                       grid=True),
        "volumes": lambda _o, h, ids: h.sets.volumes(ids, GraphRequest()),
    }  # fmt: skip


@pytest.mark.parametrize("name", list(_asks()))
def test_e87_a_choice_costs_one_more_read_of_each_kind_at_most(name: str) -> None:
    """E.87, the limits: no choice costs no read, and 5% of the devices cost one more of each kind.

    The store is asked once for the ports of a list, whatever their number. So an answer without a
    choice has the same reads whether there are 40 devices or 4, and none of them twice.

    Args:
        name: Which answer.

    Returns:
        None

    Raises:
        None
    """
    asked: dict[int, Counter[str]] = {}
    for few in (0, 2):  # of 40
        fleet, ports = two_sites(few=few)
        store = Counted(fleet.telemetry)
        history = HistoryQueries(fleet.uow, store, EAST, fleet.clock)
        ids = [p.id for p in list(ports.values())[:6]]
        _asks()[name](_overview(fleet, telemetry=store), history, ids)
        asked[few] = store.asked
    once = ("current.interface", "changes.link_marks", "history.window", "volumes.volumes")
    assert {n for q, n in asked[0].items() if q.startswith(once)} == (
        {1} if name != "six graphs" else set()
    )
    assert all(n <= asked[0][q] + 1 for q, n in asked[2].items()), (asked[0], asked[2])
    if name == "six graphs":  # the device says who reads it: no read more
        assert asked[2] == asked[0]


def _page(fleet: Fleet, section: Section, asked: str | None = None) -> Any:
    """Work out one section of a page on the node East.

    Args:
        fleet: The fleet.
        section: The definition.
        asked: The collector that the reader asked for.

    Returns:
        Any: The view.

    Raises:
        None
    """
    chosen = fleet.collectors[asked or "east"].id
    basis = PageBasis(_overview(fleet), None, chosen, asked=chosen if asked else None)
    return section_view(basis, section)[0]


@pytest.mark.parametrize("kind", [
    SectionKind.BANDS, SectionKind.INTERFACE_GRAPHS, SectionKind.INTERFACE_TABLE,
    SectionKind.WAN_CIRCUITS])  # fmt: skip
def test_ui004_a_page_keeps_that_nobody_chose(kind: SectionKind) -> None:
    """E.87 #6: without a choice a section has West's device from West, and says so.

    Args:
        kind: The section's kind.

    Returns:
        None

    Raises:
        None
    """
    fleet, ports = two_sites(few=1, many=3)
    for port in ports.values():
        fleet.poll(_device(fleet, port), position="east", snmp=None)
        fleet.poll(_device(fleet, port), position="west")
    ids = tuple(p.id for p in ports.values())
    fields: dict[str, Any] = {"interfaces": ids} if kind is SectionKind.BANDS else {}
    if kind in (SectionKind.INTERFACE_GRAPHS, SectionKind.INTERFACE_TABLE):
        fields = {"which": Which.WAN}
    view = _page(fleet, make_section(kind, "WAN", **fields))
    assert view.collector_id is None
    assert {(r.ref.device, r.position) for r in view.interfaces} == {
        ("sw0", "west"), ("sw1", None), ("sw2", None)}  # fmt: skip
    west = _page(fleet, make_section(kind, "WAN", **fields), asked="west")
    assert west.collector_id == fleet.collectors["west"].id
    assert {r.position for r in west.interfaces} == {None}
    if kind is SectionKind.BANDS:
        named = _page(fleet, make_section(kind, "WAN", collector="East", **fields))
        assert named.collector_id == fleet.collectors["east"].id
        assert named.interfaces[0].current.in_rate.value is None


def _device(fleet: Fleet, port: Interface) -> Device:
    """Return the device of a port.

    Args:
        fleet: The fleet.
        port: The port.

    Returns:
        Device: The device.

    Raises:
        AssertionError: If there is none.
    """
    with fleet.uow() as uow:
        device = uow.devices.get(port.device_id)
    assert device is not None
    return device
