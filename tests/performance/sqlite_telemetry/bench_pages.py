"""Times of custom pages, run by hand; Appendix E.61 #16 has the numbers.

It fills a telemetry and a metadata store with a network at 86 sites, and works out the
heaviest pages that the limits allow, copies of the standard pages, and the graphs of
each site. Every answer is encoded as JSON, as the API sends it. 100 devices are the MVP
topology with 1,600 interfaces; any other number gets 7 ports for each device.

Dependencies:
    tests.performance.sqlite_telemetry.history_load, page_load, test_page_budget.

Example:
    $ uv run python -m tests.performance.sqlite_telemetry.bench_pages DIR --minutes 1440
    $ uv run python -m tests.performance.sqlite_telemetry.bench_pages DIR --devices 2600
"""

import argparse
import json
import statistics
import time
from collections.abc import Sequence
from datetime import timedelta
from pathlib import Path

from tests.contract.contract_dashboards import dashboard
from tests.performance.sqlite_telemetry.history_load import (
    build_topology,
    load_minutes,
    open_store,
)
from tests.performance.sqlite_telemetry.page_load import (
    large_topology,
    page_metadata,
    usual_figures,
)
from tests.performance.sqlite_telemetry.tele_workload import START
from tests.performance.sqlite_telemetry.test_page_budget import (
    ROUTERS,
    fullest_page,
    latency_plots,
)
from vakr.adapters.sqlite.metadata import sqlite_uow_factory
from vakr.adapters.sqlite.telemetry import SqliteTelemetry
from vakr.dashboards.templates import StandardPage, template
from vakr.domain.dashboard_frame import PageAbout
from vakr.domain.dashboard_kinds import SectionKind, Which
from vakr.domain.dashboard_sections import make_section
from vakr.domain.dashboard_widgets import (
    DeviceCriteria,
    DeviceSelection,
    InterfaceCriteria,
    InterfaceSelection,
    Widget,
)
from vakr.domain.dashboards import MAX_WIDGETS
from vakr.domain.device_terms import MAX_TERMS, DeviceTerm, TermBy
from vakr.domain.enums import InterestClass
from vakr.domain.ids import DeviceId
from vakr.ports.clock import ManualClock
from vakr.query import OverviewQueries, QuerySettings, to_jsonable
from vakr.query.dashboards import DashboardQueries

MVP_DEVICES = 100
PORTS = 7
"""Ports of each device of a large network: 2,600 devices stay under E.29's 20,000."""
K = SectionKind


def pages(overview: OverviewQueries) -> dict[str, tuple[tuple[Widget, ...], bool]]:
    """Return the pages to time, each with whether it is for one device.

    Args:
        overview: The services over the filled stores.

    Returns:
        dict[str, tuple[tuple[Widget, ...], bool]]: By label.

    Raises:
        None
    """
    index = overview.catalog.inventory()
    (region,), site = index.regions.regions, next(iter(index.sites.values()))
    ranks = fullest_page()[-2:]
    primary = InterfaceSelection("i", InterfaceCriteria(interest=InterestClass.PRIMARY), 100)
    table = make_section(K.INTERFACE_TABLE, "t", which=Which.ALL, limit=52)
    listed = DeviceSelection("d", DeviceCriteria(region_id=region.id), 50)
    kinds = tuple(DeviceTerm(TermBy.KIND, f"kind {n}") for n in range(MAX_TERMS))
    by_kind = make_section(K.DEVICES, "k", devices=kinds)

    def sites(limit: int) -> tuple[Widget, ...]:
        """Return a graph for each of some sites, over the WAN circuits.

        Args:
            limit: Most sites.

        Returns:
            tuple[Widget, ...]: One section.

        Raises:
            None
        """
        return (make_section(K.SITE_GRAPHS, "s", look="ping_wan", devices=ROUTERS, limit=limit),)

    return {
        "12 widgets of before": ((*[primary] * 10, *ranks), False),
        "24 sections, 1,200 rows, 2 rankings": (fullest_page(), False),
        "22 tables of 52 rows, 2 rankings": ((*[table] * 22, *ranks), False),
        "24 lists of 50 devices": ((listed,) * MAX_WIDGETS, False),
        "24 plots, 40 kinds each": ((by_kind,) * MAX_WIDGETS, False),
        "24 plots of latency": (latency_plots(), False),
        "one plot of latency": (latency_plots()[:1], False),
        "copy of the overview": (template(StandardPage.OVERVIEW).widgets, False),
        "copy of a site": (template(StandardPage.SITE, site).widgets, False),
        "copy of the device page": (template(StandardPage.DEVICE).widgets, True),
        "ping and WAN, 24 sites": (sites(24), False),
        "ping and WAN, 86 sites": (sites(100), False),
    }


def report(queries: DashboardQueries, label: str, widgets: Sequence[Widget],
           device: DeviceId | None, runs: int) -> str:  # fmt: skip
    """Time one page.

    Args:
        queries: The service.
        label: What the page is.
        widgets: Its sections.
        device: The device that it is open for, if it is for one.
        runs: How often to work it out, after one run that warms up.

    Returns:
        str: One line with the times and the size.

    Raises:
        None
    """
    about = PageAbout.SET if device is None else PageAbout.DEVICE
    page, took, text = dashboard(widgets=tuple(widgets), about=about), [], ""
    for _ in range(runs + 1):
        started = time.perf_counter()
        text = json.dumps(to_jsonable(queries.resolve(page, device_id=device)))
        took.append((time.perf_counter() - started) * 1000)
    took = took[1:]
    return (f"{label:38s} median {statistics.median(took):6.0f} ms  slowest {max(took):6.0f} ms"
            f"  {len(text) / 1024:6.0f} KiB")  # fmt: skip


def main() -> None:
    """Fill the stores and print one line for each page.

    Args:
        None

    Returns:
        None

    Raises:
        SystemExit: If an argument is not valid.
    """
    parser = argparse.ArgumentParser(description="Time custom pages (Appendix E.61).")
    parser.add_argument("directory", type=Path, help="a new, empty directory for the databases")
    parser.add_argument("--devices", type=int, default=MVP_DEVICES)
    parser.add_argument("--minutes", type=int, default=17)
    parser.add_argument("--runs", type=int, default=10)
    args = parser.parse_args()
    args.directory.mkdir(parents=True)
    mvp = args.devices == MVP_DEVICES
    topo = build_topology(21) if mvp else large_topology(args.devices, PORTS)
    store, telemetry = open_store(args.directory)
    inventory = page_metadata(topo, args.directory)
    load_minutes(SqliteTelemetry(store), topo, args.minutes)
    now = START + timedelta(minutes=args.minutes)
    usual_figures(store, now)
    clock, metadata = ManualClock(now), sqlite_uow_factory(inventory)
    overview = OverviewQueries(metadata, telemetry, QuerySettings(timezone="UTC"), clock)
    queries = DashboardQueries(metadata, overview, clock)
    print(f"{args.devices} devices, {len(topo.interfaces)} interfaces, {args.minutes} minutes")
    for label, (widgets, for_one) in pages(overview).items():
        device = DeviceId(topo.devices[0]) if for_one else None
        print(report(queries, label, widgets, device, args.runs), flush=True)
    inventory.close()
    store.close()


if __name__ == "__main__":
    main()
