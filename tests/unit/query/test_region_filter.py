"""Lists, rankings and the overview in regions: META-014, CFG-012, DASH-001 (E.28 #13).

A region stands for its sites and those of every region inside it. The
filter is worked out from the inventory index once for each request, and a
dashboard widget takes it as ``region_id`` (DASH-006, DASH-007).

Dependencies:
    pytest; tests.unit.query.region_testkit.

Example:
    $ uv run pytest tests/unit/query/test_region_filter.py
"""

from dataclasses import replace

import pytest

from tests.contract import contract_samples as samples
from tests.contract.contract_dashboards import dashboard
from tests.unit.query.history_testkit import catalog, overview, rankings
from tests.unit.query.region_testkit import regional_fleet
from vakr.domain.dashboard_widgets import (
    DeviceCriteria,
    DeviceSelection,
    InterfaceCriteria,
    InterfaceSelection,
    RankingKind,
    RankingWidget,
)
from vakr.domain.ids import RegionId, SiteId, new_id
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.domain.region_tree import RegionTree
from vakr.query import DeviceListRequest, DeviceSort, QueryLimits, QuerySettings
from vakr.query.catalog_index import IndexCache
from vakr.query.catalog_order import InterfaceListRequest
from vakr.query.catalog_scope import InterfaceScope
from vakr.query.dashboard_views import (
    DeviceWidgetView,
    RankingWidgetView,
    SelectionWidgetView,
)
from vakr.query.dashboards import DashboardQueries
from vakr.query.overview import DeviceScope
from vakr.query.ranking_views import RankingRequest
from vakr.tui.device_screen import summary_lines

NOWHERE = "no such region"
CASES = [
    ("Americas", None, ["core1 Gi0/0/1", "lab-us Gi0/0/1"], ["core1", "lab-us"]),
    ("Central US", None, ["core1 Gi0/0/1", "lab-us Gi0/0/1"], ["core1", "lab-us"]),
    ("Texas", None, ["core1 Gi0/0/1"], ["core1"]),
    ("EMEA", None, ["core1 Gi0/0/2", "lab-eu Gi0/0/1"], ["lab-eu"]),
    ("Central EU", None, ["lab-eu Gi0/0/1"], ["lab-eu"]),
    ("Old", None, [], []),
    (NOWHERE, None, [], []),
    ("Americas", "Dallas", ["core1 Gi0/0/1"], ["core1"]),
    ("Americas", "Lab EU", [], []),
    (None, "Lab EU", ["lab-eu Gi0/0/1"], ["lab-eu"]),
]
"""A region, a site, the interfaces they leave (the override of ``core1 Gi0/0/2`` is in
EMEA), and the devices."""


@pytest.mark.parametrize(("region", "site", "interfaces", "devices"), CASES)
def test_meta014_cfg012_a_region_covers_every_region_inside_it(
    region: str | None, site: str | None, interfaces: list[str], devices: list[str]
) -> None:
    """META-014, CFG-012: each list and both rankings, inner regions and the override included.

    Args:
        region: The region to filter by, if any.
        site: The site to filter by as well, if any.
        interfaces: The interfaces that are left.
        devices: The devices that are left.

    Returns:
        None

    Raises:
        None
    """
    fleet, ids = regional_fleet()
    region_id = RegionId(ids.get(region, new_id(RegionId))) if region else None
    site_id = SiteId(ids[site]) if site else None
    scope = InterfaceScope(region_id=region_id, site_id=site_id)
    rows = catalog(fleet).interface_list(InterfaceListRequest(scope=scope)).rows
    assert sorted(f"{r.ref.device} {r.ref.name}" for r in rows) == interfaces
    circuits = catalog(fleet).wan_circuits(scope).rows
    wan = [name for name in interfaces if name.endswith("/1")]
    assert [f"{r.ref.device} {r.ref.name}" for r in circuits] == wan
    for rank in (rankings(fleet).top_utilization, rankings(fleet).top_errors):
        view = rank(RankingRequest(scope=scope))
        refs = [r.interface for r in view.rows] + [x.interface for x in view.excluded]
        assert sorted(f"{r.device} {r.name}" for r in refs) == interfaces
    listed = overview(fleet).browse(
        DeviceScope(region_id=region_id, site_id=site_id), DeviceListRequest(sort=DeviceSort.NAME)
    )
    assert [r.name for r in listed.rows] == devices


def test_meta014_a_loop_in_stored_regions_ends_and_covers_its_sites() -> None:
    """META-014, E.41 #7: damaged data never hangs a list; every region of a loop is in it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, ids = regional_fleet()
    service = catalog(fleet)
    index = service.inventory()
    top, inner = RegionId(ids["Americas"]), RegionId(ids["Central US"])
    looped = [replace(r, parent_id=inner) if r.id == top else r for r in index.regions.regions]
    damaged = replace(index, regions=RegionTree(looped))
    everywhere = {ids["Dallas"], ids["Lab US"]}
    assert damaged.sites_at(None, top) == damaged.sites_at(None, inner) == everywhere
    found = damaged.region_of(damaged.sites[SiteId(ids["Lab US"])])
    assert found is not None
    assert found.path == "Americas > Central"


def test_meta015_rows_tell_two_sites_of_one_name_apart() -> None:
    """META-015, DASH-001: rows give the region's path beside the site's name, and sort by it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, ids = regional_fleet()
    fleet.device("lab-us2", site_id=ids["Lab US"], poll_address="192.0.2.9")
    rows = overview(fleet).device_list(DeviceListRequest(sort=DeviceSort.SITE)).rows
    assert [(r.name, r.site.value, r.region.value) for r in rows] == [
        ("core1", "Dallas", "Americas > Central > Texas"),
        ("lab-us", "Lab", "Americas > Central"),
        ("lab-us2", "Lab", "Americas > Central"),
        ("lab-eu", "Lab", "EMEA > Central"),
        ("spare", None, None),
    ]
    assert rows[-1].region.reason == "no site assigned"
    circuits = {
        r.ref.device: (r.ref.site, r.ref.region) for r in catalog(fleet).wan_circuits().rows
    }
    assert circuits["lab-us"] == ("Lab", "Americas > Central")
    assert circuits["lab-eu"] == ("Lab", "EMEA > Central")
    assert circuits["spare"] == (None, None)
    view = overview(fleet).device_detail("lab-eu")
    assert view is not None
    facts = {label: reading.text for label, reading in view.facts}
    assert (facts["Site"], facts["Region"]) == ("Lab", "EMEA > Central")
    assert "site Lab in EMEA > Central · tags" in summary_lines(view)[0]
    spare = overview(fleet).device_detail("spare")
    assert spare is not None
    assert "site — (no site assigned) · tags" in summary_lines(spare)[0]


def test_meta014_a_site_with_no_region_says_so() -> None:
    """META-014: a missing region is told with its reason, never as an empty path.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, _ = regional_fleet()
    loose = fleet.add("sites", samples.site("Loose", code=None))
    fleet.device("edge", site_id=loose.id, poll_address="192.0.2.9")
    row = next(r for r in overview(fleet).device_list().rows if r.name == "edge")
    assert (row.site.value, row.region.value, row.region.reason) == (
        "Loose", None, "the site is in no region")  # fmt: skip


def test_ui009_quick_filters_offer_regions_and_tell_sites_apart() -> None:
    """UI-009, META-014, META-015: regions by path, and each site with its region.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, ids = regional_fleet()
    filters = overview(fleet).overview().filters
    assert filters.regions == (
        (str(ids["Americas"]), "Americas"),
        (str(ids["Central US"]), "Americas > Central"),
        (str(ids["Texas"]), "Americas > Central > Texas"),
        (str(ids["EMEA"]), "EMEA"),
        (str(ids["Central EU"]), "EMEA > Central"),
        (str(ids["Old"]), "EMEA > Old"),
    )
    assert [name for _, name in filters.sites] == [
        "Closed (EMEA > Old)", "Dallas (Americas > Central > Texas)", "Lab (Americas > Central)",
        "Lab (EMEA > Central)", "Paris (EMEA)"]  # fmt: skip


@pytest.mark.parametrize(
    ("text", "regions", "sites"),
    [
        ("centr", ["Central|Americas|name", "Central|EMEA|name"], []),
        ("am", ["Americas||name"], []),
        ("Americas", ["Americas||name"], []),
        ("americas>CENTRAL", ["Central|Americas|path", "Texas|Americas > Central|path"],
         ["Dallas|Americas > Central > Texas|path", "Lab|Americas > Central|path"]),
        ("emea > central > lab", [], ["Lab|EMEA > Central|path"]),
        ("lab2", [], ["Lab|EMEA > Central|code"]),
        ("emea >", ["Central|EMEA|path", "Old|EMEA|path"],
         ["Closed|EMEA > Old|path", "Lab|EMEA > Central|path", "Paris|EMEA|path"]),
    ],
)  # fmt: skip
def test_meta014_search_finds_regions_and_sites_by_name_code_or_path(
    text: str, regions: list[str], sites: list[str]
) -> None:
    """META-014, 12.1: text with ``>`` is compared with paths; other text never is.

    Args:
        text: What is searched.
        regions: The regions found, as ``label|detail|matched``.
        sites: The sites found.

    Returns:
        None

    Raises:
        None
    """
    fleet, ids = regional_fleet()
    found = catalog(fleet).search(text)
    for kind, expected in (("region", regions), ("site", sites)):
        hits = [h for h in found.hits if h.kind.value == kind]
        assert [f"{h.label}|{h.detail}|{h.matched}" for h in hits] == expected
        assert {h.id for h in hits} <= {str(i) for i in ids.values()}


def test_meta015_search_shows_a_device_with_its_site_and_region() -> None:
    """META-015, 12.1: the context of a device hit tells two sites of one name apart.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, _ = regional_fleet()
    hits = [h for h in catalog(fleet).search("lab-").hits if h.kind.value == "device"]
    assert [h.detail for h in hits] == ["Lab (EMEA > Central)", "Lab (Americas > Central)"]


def test_meta014_an_override_on_a_device_with_no_site_counts() -> None:
    """META-014, META-006: an interface's region is that of its own site, else its device's.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, ids = regional_fleet()
    with fleet.uow() as uow:
        spare = uow.devices.get_by_name("spare")
    assert spare is not None
    here = InterfaceAnnotation(site_override=SiteId(ids["Dallas"]))
    fleet.interface(spare, "Gi0/0/9", if_type=6, annotation=here)
    scope = InterfaceScope(region_id=RegionId(ids["Texas"]))
    rows = catalog(fleet).interface_list(InterfaceListRequest(scope=scope)).rows
    assert [r.ref.name for r in rows if r.ref.device == "spare"] == ["Gi0/0/9"]


def test_dash006_meta014_dashboard_widgets_cover_a_region() -> None:
    """DASH-006, META-014, META-015: each kind of widget takes a region, and names it by path.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, ids = regional_fleet()
    region = RegionId(ids["Central US"])
    board = dashboard(widgets=(
        InterfaceSelection("All", InterfaceCriteria(region_id=region)),
        DeviceSelection("Devices", DeviceCriteria(region_id=region)),
        RankingWidget("Top", RankingKind.UTILIZATION, InterfaceCriteria(region_id=region)),
        DeviceSelection("Lab", DeviceCriteria(region_id=region, site_id=SiteId(ids["Lab US"]))),
        DeviceSelection("Gone", DeviceCriteria(region_id=new_id(RegionId))),
    ))  # fmt: skip
    view = DashboardQueries(fleet.uow, overview(fleet), fleet.clock).resolve(board)
    listed, devices, ranked, lab, gone = view.widgets
    assert isinstance(listed, SelectionWidgetView)
    assert sorted(r.ref.device for r in listed.rows) == ["core1", "lab-us"]
    assert (listed.criteria.region, listed.criteria.text) == (
        "Americas > Central", "region Americas > Central")  # fmt: skip
    assert isinstance(devices, DeviceWidgetView)
    assert sorted(r.name for r in devices.rows) == ["core1", "lab-us"]
    assert isinstance(ranked, RankingWidgetView)
    assert ranked.utilization is not None
    assert ranked.utilization.candidates == 2
    assert isinstance(lab, DeviceWidgetView)
    assert [r.name for r in lab.rows] == ["lab-us"]
    assert lab.criteria.text == "site Lab (Americas > Central), region Americas > Central"
    assert isinstance(gone, DeviceWidgetView)
    assert (gone.rows, gone.criteria.text) == ((), "region unknown region")


def test_e29_sites_and_regions_have_a_read_bound_of_their_own() -> None:
    """E.29, META-014: few devices never hide a site; an index cut short says so.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, _ = regional_fleet()
    whole = IndexCache(fleet.uow, QuerySettings(limits=QueryLimits(max_devices=4))).get()
    assert (len(whole.sites), len(whole.regions.regions), whole.truncated) == (5, 6, False)
    cut = IndexCache(fleet.uow, QuerySettings(limits=QueryLimits(max_sites=5))).get()
    assert (len(cut.sites), len(cut.regions.regions), cut.truncated) == (5, 5, True)
    assert {cut.region_of(s) is None for s in cut.sites.values()} == {True, False}
