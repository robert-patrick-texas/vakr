"""Times of the answers behind the standard pages, run by hand (Appendix E.61 #16).

The overview, the device list, one site, the site summaries and latency against usual, each
with an inventory that did not change since the last answer, and each again after one port
got a new comment, which is the first answer after any change.

Dependencies:
    tests.performance.sqlite_telemetry.bench_network.

Example:
    $ uv run python -m tests.performance.sqlite_telemetry.bench_views DIR --devices 2600
"""

import itertools
from collections.abc import Callable
from dataclasses import replace
from functools import partial
from typing import Any

from tests.contract.contract_dashboards import dashboard
from tests.contract.contract_samples import API_MANAGED
from tests.performance.sqlite_telemetry.bench_network import Network, arguments, timed
from vakr.dashboards.templates import StandardPage, template
from vakr.domain.ids import InterfaceId
from vakr.query import DeviceListRequest, DeviceScope, InterfaceListRequest, InterfaceScope
from vakr.query.delay_views import DelayRequest


def views(network: Network) -> dict[str, Callable[[], Any]]:
    """Return the answers to time.

    Args:
        network: The filled stores.

    Returns:
        dict[str, Callable[[], Any]]: By label.

    Raises:
        None
    """
    overview = network.overview
    index = overview.catalog.inventory()
    site = next(iter(index.sites))
    here = DeviceScope(site_id=site)
    ports = InterfaceListRequest(scope=InterfaceScope(site_id=site), limit=50)
    drafts = {"the overview": template(StandardPage.OVERVIEW),
              "a site": template(StandardPage.SITE, index.sites[site])}  # fmt: skip
    return {
        "overview": overview.overview,
        "device list, 50 rows": partial(overview.device_list, DeviceListRequest(limit=50)),
        "device list, 500 rows": partial(overview.device_list, DeviceListRequest(limit=500)),
        "devices of one site": partial(overview.browse, here, DeviceListRequest(limit=50)),
        "interfaces of one site": partial(overview.catalog.interface_list, ports),
        "site summaries": overview.boards.view,
        "latency against usual, 50 rows": partial(overview.delays.view, None, DelayRequest()),
        "one device": partial(overview.device_detail, str(network.topology.devices[0])),
        "interface list, 50 rows": partial(overview.catalog.interface_list,
                                           InterfaceListRequest(limit=50)),
    } | {
        f"copy of {name}": partial(network.pages.resolve, page)
        for name, page in ((n, dashboard(widgets=d.widgets)) for n, d in drafts.items())
    }  # fmt: skip


def main() -> None:
    """Print one line for each answer, with the inventory unchanged and just changed.

    Args:
        None

    Returns:
        None

    Raises:
        SystemExit: If an argument is not valid.
    """
    args = arguments("Time the standard pages (Appendix E.61).")
    network = Network(args.directory, args.devices, args.minutes, args.ports)
    count = itertools.count()
    port = InterfaceId(network.topology.interfaces[0][0])

    def change() -> None:
        """Give one port a new comment, so that the inventory in memory is out of date.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        with network.metadata() as uow:
            stored = uow.interfaces.get(port)
            assert stored is not None
            uow.interfaces.update(replace(stored, comment=f"change {next(count)}"),
                                  writer=API_MANAGED)  # fmt: skip
            uow.commit()

    print(network)
    for label, answer in views(network).items():
        print(timed(label, answer, args.runs), flush=True)
        print(timed("  just after a change", answer, args.runs, change), flush=True)
    network.close()


if __name__ == "__main__":
    main()
