"""An inventory of 86 sites for the custom-page budget, over the MVP workload (12.9, E.61 #16).

The telemetry is ``tele_workload``'s: 100 devices, 1,600 interfaces, two collectors. The
metadata is a real SQLite store with the same UUIDs: a router at each of 86 sites and 14
switches, each with the hardware that names its model in the catalog. Each device with
enough ports has two WAN circuits, one High priority and two Primary interfaces.

Dependencies:
    tests.performance.sqlite_telemetry.tele_workload; tests.contract.contract_samples;
    tests.unit.query.hardware_testkit.
    vakr.adapters: The SQLite metadata store.

Example:
    >>> SITES
    86
"""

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
from vakr.domain.enums import InterestClass
from vakr.domain.ids import DeviceId
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.inventory.source.bundle import read_bundle

SITES = 86
"""Sites of the owner's example (plan of 2026-12-24)."""
_WAN = InterfaceAnnotation(is_wan_circuit=True, carrier="Example ISP")
_MARKS = {1: _WAN, 2: _WAN, 3: InterfaceAnnotation(interest=InterestClass.HIGH),
          4: InterfaceAnnotation(interest=InterestClass.PRIMARY),
          5: InterfaceAnnotation(interest=InterestClass.PRIMARY)}  # fmt: skip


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
            uow.devices.add(samples.device(f"s{n % SITES:02d}-{role}-01", id=DeviceId(device),
                                           poll_address=f"192.0.2.{n + 1}",
                                           site_id=sites[n % SITES].id))  # fmt: skip
        for iface, device, index, _base, _size in topo.interfaces:
            uow.interfaces.add(samples.interface(
                DeviceId(device), f"Te0/0/{index}", id=iface, if_index=index, if_type=6,
                if_high_speed=10_000, annotation=_MARKS.get(index, InterfaceAnnotation()),
            ))  # fmt: skip
        catalog = read_bundle(CATALOG.read_bytes()).catalog
        assert catalog is not None
        uow.model_catalog.replace(catalog)
        uow.commit()
    for n, device in enumerate(topo.devices):  # what the devices report of their model
        store_hardware(sqlite_uow_factory(store), DeviceId(device),
                       "router" if n < SITES else "stack3")  # fmt: skip
    return store
