"""An inventory of 86 sites for the custom-page budget, over the MVP workload (12.9, E.61 #16).

``large_topology`` builds the same for a large network, for ``bench_pages``.

The telemetry is ``tele_workload``'s: 100 devices, 1,600 interfaces, two collectors. The
metadata is a real SQLite store with the same UUIDs: a router at each of 86 sites and 14
switches, each with the hardware that names its model in the catalog. Each device with
enough ports has one High priority and two Primary interfaces, and each router two WAN
circuits.

Dependencies:
    tests.performance.sqlite_telemetry.tele_workload; tests.contract.contract_samples;
    tests.unit.query.hardware_testkit.
    vakr.adapters: The SQLite metadata store.

Example:
    >>> SITES
    86
"""

from datetime import datetime
from pathlib import Path

from tests.contract import contract_samples as samples
from tests.performance.sqlite_telemetry.tele_workload import Topology
from tests.unit.adapters.sqlite.sqlite_testkit import migrated_store
from tests.unit.inventory.source_bundles import CATALOG
from tests.unit.query.hardware_testkit import store_hardware
from vakr.adapters.sqlite.metadata import (
    METADATA_FILE,
    SqliteMetadataStore,
    sqlite_uow_factory,
)
from vakr.adapters.sqlite.telemetry import SqliteTelemetryStore
from vakr.domain.enums import InterestClass
from vakr.domain.ids import CollectorId, DeviceId, InterfaceId, new_id
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.domain.timestamps import to_epoch_us
from vakr.inventory.source.bundle import read_bundle

SITES = 86
"""Sites of the owner's example (plan of 2026-12-24)."""
_WAN = InterfaceAnnotation(is_wan_circuit=True, carrier="Example ISP")
_MARKS = {1: _WAN, 2: _WAN, 3: InterfaceAnnotation(interest=InterestClass.HIGH),
          4: InterfaceAnnotation(interest=InterestClass.PRIMARY),
          5: InterfaceAnnotation(interest=InterestClass.PRIMARY)}  # fmt: skip


def large_topology(devices: int, ports: int) -> Topology:
    """Build a network of many devices with a few ports each, seen by two collectors.

    Args:
        devices: How many devices.
        ports: Ports of each device.

    Returns:
        Topology: The inventory.

    Raises:
        None
    """
    made = tuple(new_id(DeviceId) for _ in range(devices))
    wires = tuple((new_id(InterfaceId), device, n + 1, 1e6 * (n + 1), 500)
                  for device in made for n in range(ports))  # fmt: skip
    return Topology((new_id(CollectorId), new_id(CollectorId)), made, wires)


def usual_figures(store: SqliteTelemetryStore, now: datetime) -> None:
    """Give every device a usual delay at each collector, as the hourly pass stores it (E.60 #9).

    Without one, no poll is judged, and a page would seem cheaper than it is.

    Args:
        store: The store, with results of every device.
        now: When the figures were worked out.

    Returns:
        None

    Raises:
        None
    """
    with store.writing() as conn:
        conn.execute("INSERT INTO latency_usual SELECT c.collector_key, d.device_key, ?, 1344, "
                     "20000.0, 500.0 FROM dict_collector c CROSS JOIN dict_device d",
                     (to_epoch_us(now),))  # fmt: skip


def page_metadata(topo: Topology, directory: Path) -> SqliteMetadataStore:
    """Fill a metadata store with the topology's devices at 86 sites.

    Args:
        topo: The workload topology.
        directory: Where the database lives.

    Returns:
        SqliteMetadataStore: The open store; the caller closes it.

    Raises:
        None
    """
    store = migrated_store(directory / METADATA_FILE)
    with sqlite_uow_factory(store)() as uow:
        for name, collector in zip(("east", "west"), topo.collectors, strict=True):
            uow.collectors.add(samples.collector(name, id=collector))
        region = uow.regions.add(samples.region("Americas"))
        sites = [
            uow.sites.add(samples.site(f"Site {n:02d}", code=f"S{n:02d}", region_id=region.id))
            for n in range(SITES)
        ]
        for n, device in enumerate(topo.devices):
            role = "rtr" if n < SITES else "sw"
            name = f"s{n % SITES:02d}-{role}-{n // SITES:02d}"
            uow.devices.add(samples.device(name, id=DeviceId(device),
                                           poll_address=f"198.18.{n // 250}.{n % 250 + 1}",
                                           site_id=sites[n % SITES].id))  # fmt: skip
        routers = set(topo.devices[:SITES])
        for iface, device, index, _base, _size in topo.interfaces:
            mark = _MARKS.get(index, InterfaceAnnotation())
            if mark is _WAN and device not in routers:  # only a router has a circuit
                mark = InterfaceAnnotation()
            uow.interfaces.add(samples.interface(
                DeviceId(device), f"Te0/0/{index}", id=iface, if_index=index, if_type=6,
                if_high_speed=10_000, annotation=mark,
            ))  # fmt: skip
        catalog = read_bundle(CATALOG.read_bytes()).catalog
        assert catalog is not None
        uow.model_catalog.replace(catalog)
        uow.commit()
    for n, device in enumerate(topo.devices):  # what the devices report of their model
        store_hardware(sqlite_uow_factory(store), DeviceId(device),
                       "router" if n < SITES else "stack3")  # fmt: skip
    return store
