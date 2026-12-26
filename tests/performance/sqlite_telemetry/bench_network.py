"""One network in two stores for the benchmarks that are run by hand (Appendix E.61 #16).

``Network`` fills a telemetry and a metadata store once with a network at 86 sites, and
opens the services over them. 100 devices are the MVP topology with 1,600 interfaces; any
other number gets 7 ports for each device. A directory that a run left is used again, so a
change to the code can be timed on the same data before and after. Each time the rows of the
newest samples are built, as the collector does at its start (E.69).

Dependencies:
    tests.performance.sqlite_telemetry.history_load, page_load, tele_workload.

Example:
    >>> MVP_DEVICES, PORTS
    (100, 7)
"""

import argparse
import json
import statistics
import time
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

from tests.performance.sqlite_telemetry.history_load import (
    build_topology,
    load_minutes,
    load_past,
    load_topology,
    open_store,
    save_topology,
)
from tests.performance.sqlite_telemetry.page_load import (
    large_topology,
    page_metadata,
    usual_figures,
)
from tests.performance.sqlite_telemetry.tele_workload import START
from vakr.adapters.sqlite.metadata import METADATA_FILE, SqliteMetadataStore, sqlite_uow_factory
from vakr.adapters.sqlite.telemetry import (
    TELEMETRY_FILE,
    SqliteTelemetry,
    SqliteTelemetryStore,
    sqlite_telemetry_factory,
    telemetry_migrations,
)
from vakr.ports.clock import ManualClock
from vakr.query import OverviewQueries, QuerySettings, to_jsonable
from vakr.query.dashboards import DashboardQueries

MVP_DEVICES = 100
PORTS = 7
"""Ports of each device of a large network: 2,600 devices stay under E.29's 20,000."""
STAGED = 17
"""Minutes of results that wait in staging just before a move, when a read of it costs most."""
_TOPOLOGY = "topology.json"


class Network:
    """The stores of one network, and the services over them."""

    def __init__(self, directory: Path, devices: int, minutes: int, ports: int = PORTS,
                 days: int = 0) -> None:  # fmt: skip
        """Open a network, and fill it first when the directory is new.

        Args:
            directory: Where the databases are; created when it is missing.
            devices: How many devices a new network has.
            minutes: Minutes of telemetry of a new network, and of the kept one.
            ports: Ports of each device of a large new network.
            days: Days with a few polls before those minutes, for a new network.

        Returns:
            None

        Raises:
            OSError: If the directory cannot be written.
        """
        kept = directory / _TOPOLOGY
        if kept.exists():
            self.topology = load_topology(kept)
            telemetry_migrations(directory / TELEMETRY_FILE).migrate()  # a later schema since then
            self.store = SqliteTelemetryStore(directory / TELEMETRY_FILE)
            telemetry = sqlite_telemetry_factory(self.store)
            self._inventory = SqliteMetadataStore(directory / METADATA_FILE)
        else:
            directory.mkdir(parents=True)
            self.topology = (build_topology(21) if devices == MVP_DEVICES
                             else large_topology(devices, ports))  # fmt: skip
            self.store, telemetry = open_store(directory)
            self._inventory = page_metadata(self.topology, directory)
            backend = SqliteTelemetry(self.store)
            answering = load_past(backend, self.topology, days) if days else self.topology
            load_minutes(backend, answering, minutes, STAGED)
            usual_figures(self.store, START + timedelta(minutes=minutes))
            save_topology(self.topology, kept)
        SqliteTelemetry(self.store).build_newest()
        self.clock = clock = ManualClock(START + timedelta(minutes=minutes))
        self.metadata = sqlite_uow_factory(self._inventory)
        self.overview = OverviewQueries(self.metadata, telemetry, QuerySettings(timezone="UTC"),
                                        clock)  # fmt: skip
        self.pages = DashboardQueries(self.metadata, self.overview, clock)

    def __str__(self) -> str:
        """Say how large the network is.

        Args:
            None

        Returns:
            str: One line.

        Raises:
            None
        """
        found = self.topology
        return f"{len(found.devices)} devices, {len(found.interfaces)} interfaces"

    def close(self) -> None:
        """Close both stores.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        self._inventory.close()
        self.store.close()


def arguments(about: str, **more: type) -> argparse.Namespace:
    """Read the arguments that the benchmarks share.

    Args:
        about: What the benchmark times.
        **more: Options of one benchmark alone, by name, with the type of the value.

    Returns:
        argparse.Namespace: ``directory``, ``devices``, ``ports``, ``days``, ``minutes`` and
        ``runs``.

    Raises:
        SystemExit: If an argument is not valid.
    """
    parser = argparse.ArgumentParser(description=about)
    parser.add_argument("directory", type=Path, help="a new directory, or one that a run left")
    parser.add_argument("--devices", type=int, default=MVP_DEVICES)
    parser.add_argument("--ports", type=int, default=PORTS, help="of each device, over 100")
    parser.add_argument("--days", type=int, default=0, help="before the minutes, 4 polls each")
    parser.add_argument("--minutes", type=int, default=17)
    parser.add_argument("--runs", type=int, default=10)
    for name, kind in more.items():
        parser.add_argument(f"--{name}", type=kind)
    return parser.parse_args()


def timed(label: str, answer: Callable[[], Any], runs: int,
          before: Callable[[], None] | None = None) -> str:  # fmt: skip
    """Time one answer, encoded as JSON as the API sends it.

    Args:
        label: What the answer is.
        answer: Works it out.
        runs: How often, after one run that warms up.
        before: What to do before each run, not timed.

    Returns:
        str: One line with the times and the size.

    Raises:
        None
    """
    took, text = [], ""
    for _ in range(runs + 1):
        if before is not None:
            before()
        started = time.perf_counter()
        text = json.dumps(to_jsonable(answer()))
        took.append((time.perf_counter() - started) * 1000)
    took = took[1:]
    return (f"{label:38s} median {statistics.median(took):6.0f} ms  slowest {max(took):6.0f} ms"
            f"  {len(text) / 1024:6.0f} KiB")  # fmt: skip
