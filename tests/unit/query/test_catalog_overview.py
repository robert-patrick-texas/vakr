"""Global interface list, search, WAN/high-priority views, and the overview (12.1, 12.2, 12.5).

Requirement and test IDs: UI-017 and DASH-001 (High priority first),
API-005 and API-T02 (stable paging, totals, no duplicates), SEC-019 (no
patterns, bounded text), 12.1 search kinds, DASH-002 and UI-008 (WAN with
carrier, circuit, capacity), UI-009 (browse by site, tag, group,
carrier, admin state), UI-014 (unavailable feeds say so), TIME-005
(freshness counts).

Dependencies:
    pytest; tests.unit.query.history_testkit.

Example:
    $ uv run pytest tests/unit/query/test_catalog_overview.py
"""

from typing import Any

import pytest

from tests.contract import contract_samples as samples
from tests.unit.query.history_testkit import catalog, minutes, overview
from tests.unit.query.query_testkit import NOW, Fleet
from vakr.domain.enums import AdminState, InterestClass
from vakr.domain.errors import ValidationError
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.domain.paging import PageRequest
from vakr.ingest.incidents import LossIncident, LossKind
from vakr.ports.metadata import InterfaceFilter
from vakr.query.catalog import CatalogQueries
from vakr.query.catalog_order import InterfaceListRequest, InterfaceSort
from vakr.query.catalog_scope import InterfaceScope
from vakr.query.device_scope import DeviceScope

HIGH = InterfaceAnnotation(interest=InterestClass.HIGH)


def _fleet() -> Fleet:
    """Build two devices at two sites, with High priority, WAN, and ordinary interfaces.

    Args:
        None

    Returns:
        Fleet: The fleet.

    Raises:
        None
    """
    fleet = Fleet()
    dal, aus = fleet.site("Dallas DC1", "DAL1"), fleet.site("Austin", "AUS1")
    edge = fleet.device("edge1", site_id=aus.id)
    core = fleet.device("core1", site_id=dal.id)
    for n in (10, 2, 1):
        fleet.interface(core, f"Gi0/0/{n}", if_type=6, if_high_speed=1000)
    fleet.interface(edge, "Gi0/0/3", if_type=6, if_high_speed=1000, annotation=HIGH)
    wan = InterfaceAnnotation(
        is_wan_circuit=True,
        carrier="ACME",
        carrier_circuit_id="CKT-77",
        enterprise_circuit_id="ENT-9",
        down_bps=50_000_000,
        up_bps=50_000_000,
    )
    fleet.interface(
        core, "Gi0/1/0", if_type=6, if_high_speed=100, annotation=wan, if_alias="ACME uplink"
    )
    fleet.poll(core)
    return fleet


def test_ui017_high_priority_first_then_natural_names() -> None:
    """UI-017, DASH-001, E.42 #4: High priority leads; a WAN mark leads the Other interfaces.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    view = catalog(_fleet()).interface_list()
    names = [(r.ref.device, r.ref.name) for r in view.rows]
    assert names == [
        ("edge1", "Gi0/0/3"),
        ("core1", "Gi0/1/0"),
        ("core1", "Gi0/0/1"),
        ("core1", "Gi0/0/2"),
        ("core1", "Gi0/0/10"),
    ]
    assert [r.ref.markers for r in view.rows[:3]] == [("high",), ("WAN",), ()]
    assert (view.total, view.next_offset, view.position) == (5, None, "east")
    high = catalog(_fleet()).high_priority()
    assert [r.ref.name for r in high.rows] == ["Gi0/0/3"]


def test_api005_paging_is_stable_and_bounded() -> None:
    """API-005, API-T02: offset pages cover every row once, in order, with totals.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    service = catalog(_fleet())
    pages, offset = [], 0
    while offset is not None:
        page = service.interface_list(
            InterfaceListRequest(sort=InterfaceSort.NAME, offset=offset, limit=2)
        )
        pages.append([r.ref.interface_id for r in page.rows])
        offset = page.next_offset
    flat = [i for p in pages for i in p]
    whole = service.interface_list(InterfaceListRequest(sort=InterfaceSort.NAME))
    assert flat == [r.ref.interface_id for r in whole.rows]
    assert len(set(flat)) == 5
    bad: list[dict[str, Any]] = [
        {"limit": 0},
        {"limit": 501},
        {"offset": -1},
        {"search": "x" * 257},
    ]
    for fields in bad:
        with pytest.raises(ValidationError):
            InterfaceListRequest(**fields)


def test_12_5_list_search_scope_and_measured_order() -> None:
    """12.5, UI-009: search, scope filters, and traffic order with missing values last.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = _fleet()
    service = catalog(fleet)
    rows = service.interface_list(InterfaceListRequest(search="acme")).rows
    assert [r.ref.carrier_circuit_id for r in rows] == ["CKT-77"]
    with fleet.uow() as uow:
        aus = samples.site_named(uow, "Austin")
        busy = next(
            i
            for i in uow.interfaces.list_page(PageRequest(), InterfaceFilter()).items
            if i.if_name == "Gi0/0/2"
        )
    assert aus is not None
    scoped = service.interface_list(InterfaceListRequest(scope=InterfaceScope(site_id=aus.id)))
    assert [r.ref.site for r in scoped.rows] == ["Austin"]
    minutes(fleet, busy, range(3, 0, -1), in_bps=7e8)
    ranked = service.interface_list(InterfaceListRequest(sort=InterfaceSort.TRAFFIC))
    assert ranked.rows[0].ref.name == "Gi0/0/2"
    assert ranked.rows[0].current.in_rate.value == 7e8
    assert ranked.rows[-1].current.in_rate.value is None


def test_e59_a_measured_order_compares_the_higher_direction_or_one() -> None:
    """E.59 #8, #9, API-005: by use or traffic, in, out, or the higher; not known is last.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = _fleet()
    with fleet.uow() as uow:
        found = uow.interfaces.list_page(PageRequest(), InterfaceFilter()).items
    ports = {i.if_name: i for i in found}
    # Of 1 Gb/s: 10 % in and 60 % out, then 40 % in and 20 % out. Of 50 Mb/s: 30 % and 90 %.
    for name, in_bps, out_bps in (
        ("Gi0/0/1", 1e8, 6e8),
        ("Gi0/0/2", 4e8, 2e8),
        ("Gi0/1/0", 1.5e7, 4.5e7),
    ):
        minutes(fleet, ports[name], range(3, 0, -1), in_bps=in_bps, out_bps=out_bps)
    service = catalog(fleet)
    for sort, first in (
        (InterfaceSort.TRAFFIC, ["Gi0/0/1", "Gi0/0/2", "Gi0/1/0"]),
        (InterfaceSort.TRAFFIC_IN, ["Gi0/0/2", "Gi0/0/1", "Gi0/1/0"]),
        (InterfaceSort.TRAFFIC_OUT, ["Gi0/0/1", "Gi0/0/2", "Gi0/1/0"]),
        (InterfaceSort.UTILIZATION, ["Gi0/1/0", "Gi0/0/1", "Gi0/0/2"]),
        (InterfaceSort.UTILIZATION_IN, ["Gi0/0/2", "Gi0/1/0", "Gi0/0/1"]),
        (InterfaceSort.UTILIZATION_OUT, ["Gi0/1/0", "Gi0/0/1", "Gi0/0/2"]),
    ):
        rows = service.interface_list(InterfaceListRequest(sort=sort)).rows
        assert [r.ref.name for r in rows[:3]] == first, sort
        assert all(r.current.in_rate.value is None for r in rows[3:]), sort


def test_dash002_wan_circuits_carry_circuit_metadata() -> None:
    """DASH-002, UI-008: WAN rows name carrier, circuit, capacity, and site (E.41 #16).

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    view = catalog(_fleet()).wan_circuits()
    assert [
        (r.ref.carrier, r.ref.carrier_circuit_id, r.current.capacity.text, r.ref.site)
        for r in view.rows
    ] == [("ACME", "CKT-77", "50.0 Mb/s (circuit rate)", "Dallas DC1")]


def test_12_1_search_kinds_and_sec019_plain_text() -> None:
    """12.1, SEC-019, UI-017: every kind matches by substring; regex characters are literal.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    service = catalog(_fleet())
    found = service.search("ACME")
    assert {(h.kind.value, h.label) for h in found.hits} == {
        ("interface", "core1 Gi0/1/0"),
        ("carrier", "ACME"),
    }
    hit = next(h for h in found.hits if h.kind.value == "interface")
    assert (hit.matched, hit.interface_id is not None) == ("if_alias", True)
    assert [h.label for h in service.search("ckt-7").hits] == ["CKT-77"]
    assert [h.kind.value for h in service.search("dal").hits] == ["site"]
    assert [h.label for h in service.search("192.0.2").hits] == ["core1", "edge1"]
    assert service.search(".*").hits == ()
    assert dict(service.search("gi0/0").totals)["interface"] == 4
    with pytest.raises(ValidationError):
        service.search("x" * 257)
    assert CatalogQueries(Fleet().uow, None).search("anything").hits == ()


def test_12_1_search_matches_an_id_only_when_it_is_whole() -> None:
    """12.1, UI-017, E.54 #6: a piece of a UUID finds nothing; the whole one finds its record.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = _fleet()
    service = catalog(fleet)
    with fleet.uow() as uow:
        core = next(d for d in uow.devices.list_page(PageRequest()).items if d.name == "core1")
        port = uow.interfaces.list_page(PageRequest(), InterfaceFilter()).items[0]
    for piece in (str(core.id)[:8], str(core.id)[:-1], str(port.id)[1:]):
        assert service.search(piece).hits == (), piece
    for whole, kind in ((core.id, "device"), (port.id, "interface")):
        (hit,) = service.search(f" {str(whole).upper()} ").hits
        assert (hit.kind.value, hit.id, hit.matched) == (kind, str(whole), "id")


def test_12_2_overview_summary_feeds_and_filters() -> None:
    """12.2, TIME-005, UI-014: counts with freshness; feeds that cannot be shown say why.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = _fleet()
    incident = LossIncident.new(
        LossKind.TORN_TAIL,
        int(NOW.timestamp() * 1e6) - 60_000_000,
        detail="a torn record was dropped",
    )
    view = overview(fleet, incidents=lambda: [incident]).overview()
    assert (view.devices.total, view.devices.fresh, view.devices.never) == (2, 1, 1)
    assert sum(s.count for s in view.devices.by_status) == 2
    feeds = {f.kind: f for f in view.events}
    assert list(feeds) == ["device_state", "link_state", "restart", "rediscovery",
                           "identity_review", "telemetry_loss"]  # fmt: skip
    assert feeds["rediscovery"].available  # manual rediscoveries (E.32); none requested here
    assert feeds["rediscovery"].rows == ()
    assert feeds["telemetry_loss"].rows[0].text == "torn_tail: a torn record was dropped"
    assert view.filters.carriers == ("ACME",)
    assert [name for _, name in view.filters.sites] == ["Austin", "Dallas DC1"]
    assert view.filters.wan_circuits == 1
    assert [r.ref.name for r in view.high_priority.rows] == ["Gi0/0/3"]
    assert view.top_utilization.window_name == "15m"
    assert view.health.telemetry_ok


def test_ui009_quick_filters_leave_retired_circuits_out() -> None:
    """UI-009, E.54 #7: a retired circuit gives no carrier, and the WAN count is the WAN page's.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = _fleet()
    old = fleet.device("old1", own_admin_state=AdminState.RETIRED, poll_address="192.0.2.98")
    gone = InterfaceAnnotation(is_wan_circuit=True, carrier="Gone ISP")
    fleet.interface(old, "Gi0/0/0", if_type=6, if_high_speed=100, annotation=gone)
    filters = overview(fleet).overview().filters
    assert filters.carriers == ("ACME",)
    assert filters.wan_circuits == catalog(fleet).wan_circuits().total == 1


def test_ui009_browse_devices_by_group() -> None:
    """UI-009: the device list filtered by site, carrier, or admin state.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = _fleet()
    fleet.device("lab", own_admin_state=AdminState.DISABLED, poll_address="192.0.2.99")
    service = overview(fleet)
    with fleet.uow() as uow:
        dal = samples.site_named(uow, "Dallas DC1")
    assert dal is not None
    assert [r.name for r in service.browse(DeviceScope(site_id=dal.id)).rows] == ["core1"]
    assert [r.name for r in service.browse(DeviceScope(carrier="acme")).rows] == ["core1"]
    disabled = service.browse(DeviceScope(admin_state=AdminState.DISABLED))
    assert ([r.name for r in disabled.rows], disabled.total) == (["lab"], 1)
