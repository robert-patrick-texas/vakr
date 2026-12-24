"""The answer of a custom page at MVP scale stays within the 2 s of 12.9 (E.61 #13 and #16).

- The fullest page that the limits allow: 24 sections, 1,200 table rows, two rankings;
  and the same with 22 tables of interfaces.
- 24 lists of 50 devices, and 24 sections with 40 kinds of device each. They took the most
  time while each section judged the devices, and each term read the hardware, again.
- 24 plots of the latency of every device, for both collectors and for each one alone.
- "Ping over the WAN circuits" for each of 86 sites, in one section.

Appendix E.61 has the numbers of a full day of data, which are measured by hand.

Dependencies:
    pytest; tests.performance.sqlite_telemetry.history_load, page_load.

Example:
    $ uv run pytest tests/performance/sqlite_telemetry/test_page_budget.py
"""

import json
import time
from datetime import timedelta
from pathlib import Path

from tests.contract.contract_dashboards import dashboard
from tests.performance.sqlite_telemetry.history_load import (
    build_topology,
    load_minutes,
    open_store,
)
from tests.performance.sqlite_telemetry.page_load import SITES, page_metadata, usual_figures
from tests.performance.sqlite_telemetry.tele_workload import START
from vakr.adapters.sqlite.metadata import sqlite_uow_factory
from vakr.adapters.sqlite.telemetry import SqliteTelemetry
from vakr.domain.dashboard_kinds import PerSite, SectionKind, Which
from vakr.domain.dashboard_sections import Section, make_section
from vakr.domain.dashboard_widgets import (
    DeviceCriteria,
    DeviceSelection,
    RankingKind,
    RankingWidget,
    Widget,
)
from vakr.domain.dashboards import MAX_ROWS, MAX_WIDGETS, page_rows
from vakr.domain.device_terms import MAX_TERMS, DeviceTerm, TermBy
from vakr.ports.clock import ManualClock
from vakr.query import OverviewQueries, QuerySettings, to_jsonable
from vakr.query.dashboards import DashboardQueries
from vakr.query.section_views import SectionView

BUDGET_S = 2.0
K = SectionKind
ROUTERS = (DeviceTerm(TermBy.PATTERN, "*-rtr-*"),)


def fullest_page() -> tuple[Widget, ...]:
    """Return a page at the limit of sections, rows and rankings.

    Args:
        None

    Returns:
        tuple[Widget, ...]: 24 sections that ask for 1,200 rows.

    Raises:
        None
    """
    wan: list[Section] = [make_section(K.WAN_CIRCUITS, "w", limit=100) for _ in range(5)]
    high = [make_section(K.HIGH_PRIORITY, "h", limit=30) for _ in range(5)]
    plots = [make_section(K.DEVICES, "d", devices=ROUTERS) for _ in range(11)]
    return (
        make_section(K.INTERFACE_TABLE, "t", which=Which.ALL, limit=500), *wan, *high, *plots,
        RankingWidget("u", RankingKind.UTILIZATION, limit=25),
        RankingWidget("e", RankingKind.ERRORS, limit=25),
    )  # fmt: skip


def latency_plots() -> tuple[Section, ...]:
    """Return a page of plots of every device: each drawing, site rule and collector choice.

    Args:
        None

    Returns:
        tuple[Section, ...]: 24 sections that ask for the latency of all devices.

    Raises:
        None
    """
    looks = ("radar", "usual", "delay_loss", "map", "bars", "columns", "dots", "map")
    return tuple(make_section(K.DEVICES, look, look=look, collector=who,
                              per_site=PerSite.ONE if n == 7 else PerSite.ALL)
                 for who in ("both", "east", "west") for n, look in enumerate(looks))  # fmt: skip


def test_dash010_the_fullest_page_answers_within_the_budget(tmp_path: Path) -> None:
    """DASH-010, 12.9: 100 devices and 1,600 interfaces; the answer is built and encoded.

    Args:
        tmp_path: Directory for the database files.

    Returns:
        None

    Raises:
        None
    """
    full = fullest_page()
    assert (len(full), page_rows(full)) == (MAX_WIDGETS, MAX_ROWS)
    sites = make_section(K.SITE_GRAPHS, "s", look="ping_wan", devices=ROUTERS, limit=100)
    topo = build_topology(21)
    store, telemetry = open_store(tmp_path)
    inventory = page_metadata(topo, tmp_path)
    try:
        load_minutes(SqliteTelemetry(store), topo, 16)
        usual_figures(store, START + timedelta(minutes=16))
        clock, settings = ManualClock(START + timedelta(minutes=16)), QuerySettings(timezone="UTC")
        metadata = sqlite_uow_factory(inventory)
        overview = OverviewQueries(metadata, telemetry, settings, clock)
        queries = DashboardQueries(metadata, overview, clock)
        tables = [make_section(K.INTERFACE_TABLE, "t", which=Which.ALL, limit=52)] * 22
        (region,) = overview.catalog.inventory().regions.regions
        lists = (DeviceSelection("d", DeviceCriteria(region_id=region.id), 50),) * MAX_WIDGETS
        kinds = tuple(DeviceTerm(TermBy.KIND, f"kind {n}") for n in range(MAX_TERMS))
        by_kind = (make_section(K.DEVICES, "k", devices=kinds),) * MAX_WIDGETS
        plots = latency_plots()
        for page in (full, (*tables, *full[-2:]), lists, by_kind, plots, (sites,)):
            started = time.perf_counter()
            view = queries.resolve(dashboard(widgets=page))
            json.dumps(to_jsonable(view))
            elapsed = time.perf_counter() - started
            assert elapsed < BUDGET_S, f"{len(page)} sections took {elapsed:.2f} s"
    finally:
        inventory.close()
        store.close()
    (found,) = view.widgets
    assert isinstance(found, SectionView)
    assert (len(found.sites), found.total) == (SITES, SITES)
    assert all(s.circuits_total >= len(s.circuits) for s in found.sites)
    assert view.telemetry.value == "ok"
