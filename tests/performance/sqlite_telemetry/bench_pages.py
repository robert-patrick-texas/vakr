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

from functools import partial

from tests.contract.contract_dashboards import dashboard
from tests.performance.sqlite_telemetry.bench_network import Network, arguments, timed
from tests.performance.sqlite_telemetry.test_page_budget import (
    ROUTERS,
    fullest_page,
    latency_plots,
)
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
from vakr.query import OverviewQueries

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


def main() -> None:
    """Fill the stores, or open those that a run left, and print one line for each page.

    Args:
        None

    Returns:
        None

    Raises:
        SystemExit: If an argument is not valid.
    """
    args = arguments("Time custom pages (Appendix E.61).")
    network = Network(args.directory, args.devices, args.minutes, args.ports)
    print(f"{network}, {args.minutes} minutes")
    for label, (widgets, for_one) in pages(network.overview).items():
        device = DeviceId(network.topology.devices[0]) if for_one else None
        page = dashboard(widgets=widgets, about=PageAbout.DEVICE if for_one else PageAbout.SET)
        print(timed(label, partial(network.pages.resolve, page, device_id=device), args.runs),
              flush=True)  # fmt: skip
    network.close()


if __name__ == "__main__":
    main()
