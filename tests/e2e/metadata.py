"""Write the end-to-end fleet into ``metadata.db`` through the repositories (WEB-T01 to WEB-T03).

``seed_metadata`` stores the sites, tags, groups, collectors, devices,
interfaces, and one open identity review of ``tests.e2e.fleet`` exactly as
the inventory service would, through the SQLite unit of work: no SQL here.
It returns the records, so the telemetry seed and the fixture collector
know every UUID, and ``Seeded.fixtures`` lists them for the browser tests.

Dependencies:
    vakr.adapters.sqlite.metadata: The store and unit of work.
    tests.contract.contract_samples, contract_metadata_identity: Record builders.

Safety:
    Writes only to the relocated install it is given; holds no credential.

Example:
    >>> Seeded.__name__
    'Seeded'
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

from tests.contract import contract_samples as samples
from tests.contract.contract_metadata_identity import review
from tests.e2e.fleet import (
    COLLECTORS,
    DEVICES,
    FILE_MANAGED,
    GROUPS,
    REGIONS,
    SITES,
    TAGS,
    DeviceSpec,
    IfaceSpec,
)
from vakr.adapters.sqlite.metadata import METADATA_FILE, SqliteMetadataStore, sqlite_uow_factory
from vakr.domain.catalog import Collector
from vakr.domain.collector_choice import CollectorChoice, CollectorMode, chosen
from vakr.domain.enums import AdminState, DeviceForm, InterfaceLifecycle
from vakr.domain.hardware import DeclaredHardware
from vakr.domain.interfaces import Interface, InterfaceAnnotation
from vakr.domain.inventory import API_MANAGED, Device
from vakr.domain.regions import Region
from vakr.domain.source import FromSource
from vakr.inventory.model import FILE_OWNER
from vakr.policy.classify import classify
from vakr.policy.keywords import packaged_keywords

type SitePlan = tuple[tuple[str, str | None, str | None, str | None], ...]
"""Name, code, time zone, and region of each site, as ``tests.e2e.fleet.SITES`` has them."""
_ADMIN = {"disabled": AdminState.DISABLED, "retired": AdminState.RETIRED}
ETHERNET = 6


@dataclass
class Seeded:
    """Everything the seed stored.

    Attributes:
        collectors: Collector records by name.
        devices: Device records by name.
        specs: Device plans by name.
        interfaces: Interface records by ``device/ifName``.
        iface_specs: Interface plans by ``device/ifName``.
        labels: Site, tag, and group UUIDs by kind and name.
        reviews: Open review UUIDs.
        healthy: The collectors that give data.
    """

    collectors: dict[str, Collector] = field(default_factory=dict)
    devices: dict[str, Device] = field(default_factory=dict)
    specs: dict[str, DeviceSpec] = field(default_factory=dict)
    interfaces: dict[str, Interface] = field(default_factory=dict)
    iface_specs: dict[str, IfaceSpec] = field(default_factory=dict)
    labels: dict[str, dict[str, str]] = field(default_factory=dict)
    reviews: list[str] = field(default_factory=list)
    healthy: tuple[str, ...] = ("east",)

    def fixtures(self, scenario: str, anchor: datetime) -> dict[str, Any]:
        """Describe the seed for the browser tests (UUIDs and names only, no secrets).

        Args:
            scenario: One of ``tests.e2e.seed.SCENARIOS``.
            anchor: The seed's "now", aligned to the minute (UTC).

        Returns:
            dict[str, Any]: JSON-ready fixtures.

        Raises:
            None
        """
        return {
            "scenario": scenario,
            "anchor": anchor.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "collectors": {n: str(c.id) for n, c in self.collectors.items()},
            "devices": {n: str(d.id) for n, d in self.devices.items()},
            "interfaces": {k: str(i.id) for k, i in self.interfaces.items()},
            "sites": self.labels.get("sites", {}),
            "regions": self.labels.get("regions", {}),
            "tags": self.labels.get("tags", {}),
            "groups": self.labels.get("groups", {}),
            "reviews": list(self.reviews),
        }


HIRDIR_DEVICE = "dist1"
"""The device with a key in hirdir, as it stands before a person confirms the match (E.43)."""
IN_HIRDIR: dict[str, Any] = {
    "hid": UUID("0193a8e2-6c1f-7a10-8b2c-3d4e5f001001"),
    "from_source": FromSource("dist1", "dist1.example.net",
                              UUID("0193a8e2-6c1f-7a10-8b2c-3d4e5f000030"), "Example Ops",
                              DeviceForm.SINGLE),
}  # fmt: skip
"""What hirdir says of it (META-016). ``devices.spec.ts`` opens it by this key."""


def _bps(mbps: int | None) -> int | None:
    """Convert a planned rate into the stored one.

    Args:
        mbps: Mbit/s, or ``None`` for a blank rate.

    Returns:
        int | None: Bits per second; a blank rate stays blank.

    Raises:
        None
    """
    return None if mbps is None else mbps * 1_000_000


def _annotation(spec: IfaceSpec) -> InterfaceAnnotation:
    """Build an interface's operator annotation from its plan.

    Args:
        spec: The plan.

    Returns:
        InterfaceAnnotation: Interest, sticky, WAN circuit metadata.

    Raises:
        None
    """
    return InterfaceAnnotation(
        interest=spec.tier, sticky=spec.sticky, is_wan_circuit=spec.wan, carrier=spec.carrier,
        carrier_circuit_id=spec.circuit, enterprise_circuit_id=spec.enterprise,
        circuit_type=spec.circuit_type, port_bps=_bps(spec.port_mbps),
        down_bps=_bps(spec.down_mbps), up_bps=_bps(spec.up_mbps),
    )  # fmt: skip


def _interface(device: Device, spec: IfaceSpec, now: datetime) -> Interface:
    """Build an interface record from its plan.

    Args:
        device: The owning device.
        spec: The plan.
        now: The seed's "now" (UTC).

    Returns:
        Interface: The record (not stored yet).

    Raises:
        None
    """
    owner = FILE_OWNER if f"{device.name}/{spec.name}" in FILE_MANAGED else API_MANAGED
    since = now - timedelta(minutes=spec.down_min) if spec.down_min else None
    lifecycle = InterfaceLifecycle.INACTIVE if since else InterfaceLifecycle.ACTIVE
    return samples.interface(
        device.id, spec.name, if_index=spec.if_index, if_descr=spec.name, if_alias=spec.alias,
        if_type=ETHERNET, if_high_speed=spec.speed_mbps, if_speed=None, mac=spec.mac,
        addresses=spec.addresses, annotation=_annotation(spec), managed_by=owner,
        from_description=classify(spec.alias, packaged_keywords()).said,
        lifecycle=lifecycle, inactive_since=since,
    )  # fmt: skip


def _regions(uow: Any) -> dict[str, Region]:
    """Store the planned regions, each after the one it is inside.

    Args:
        uow: An open unit of work.

    Returns:
        dict[str, Region]: The records by name.

    Raises:
        None
    """
    stored: dict[str, Region] = {}
    for name, code, parent in REGIONS:
        stored[name] = uow.regions.add(samples.region(
            name, code=code, parent_id=stored[parent].id if parent else None,
            managed_by=FILE_OWNER if name in FILE_MANAGED else API_MANAGED))  # fmt: skip
    return stored


def _labels(uow: Any, seeded: Seeded, planned: SitePlan) -> dict[str, dict[str, Any]]:
    """Store regions, sites, tags, groups, and collectors.

    Args:
        uow: An open unit of work.
        seeded: Receives the collectors and label UUIDs.
        planned: The sites.

    Returns:
        dict[str, dict[str, Any]]: Records by kind and key (site code or name, tag, group name).

    Raises:
        None
    """
    regions = _regions(uow)
    sites = {code or name: uow.sites.add(samples.site(
                 name, code=code, time_zone=zone, region_id=regions[at].id if at else None,
                 managed_by=FILE_OWNER if name in FILE_MANAGED else API_MANAGED))
             for name, code, zone, at in planned}  # fmt: skip
    tags = {name: uow.tags.add(samples.tag(name)) for name in TAGS}
    groups = {name: uow.groups.add(samples.group(name)) for name in GROUPS}
    for name in COLLECTORS:
        seeded.collectors[name] = uow.collectors.add(samples.collector(name))
    seeded.labels = {
        "sites": {s.name: str(s.id) for s in sites.values()},
        "regions": {n: str(r.id) for n, r in regions.items()},
        "tags": {n: str(t.id) for n, t in tags.items()},
        "groups": {n: str(g.id) for n, g in groups.items()},
    }
    return {"sites": sites, "tags": tags, "groups": groups}


def _source(spec: DeviceSpec) -> dict[str, Any]:
    """Return what hirdir says of a device, as record fields.

    Args:
        spec: The plan.

    Returns:
        dict[str, Any]: The key and the facts of ``HIRDIR_DEVICE``, a planned kind, or nothing.

    Raises:
        None
    """
    if spec.name == HIRDIR_DEVICE:
        return IN_HIRDIR
    if spec.kind is None:
        return {}
    return {"from_source": FromSource(hardware=DeclaredHardware(type=spec.kind))}


def _choices(seeded: Seeded, spec: DeviceSpec, now: datetime) -> tuple[CollectorChoice, ...]:
    """Return what a person chose for East, one change after the other (MPOS-009, E.87).

    Args:
        seeded: The records, with the collectors.
        spec: The device.
        now: The seed's "now" (UTC).

    Returns:
        tuple[CollectorChoice, ...]: Empty for a device of both collectors.

    Raises:
        None
    """
    east, held = seeded.collectors["east"].id, ()
    for first, last in spec.east_off:
        held = chosen(held, east, CollectorMode.OFF, now - timedelta(minutes=first))
        if last:
            held = chosen(held, east, CollectorMode.ON, now - timedelta(minutes=last))
    return held


def _devices(uow: Any, seeded: Seeded, labels: dict[str, dict[str, Any]],
             planned: tuple[DeviceSpec, ...], now: datetime) -> None:  # fmt: skip
    """Store every planned device and its interfaces.

    Args:
        uow: An open unit of work.
        seeded: Receives the records.
        labels: Sites, tags, and groups from ``_labels``.
        planned: The devices.
        now: The seed's "now" (UTC).

    Returns:
        None

    Raises:
        None
    """
    for spec in planned:
        site = labels["sites"][spec.site].id if spec.site else None
        device = uow.devices.add(samples.device(
            spec.name, poll_address=spec.address, site_id=site,
            own_admin_state=_ADMIN.get(spec.behavior, AdminState.ENABLED),
            tags=frozenset(labels["tags"][t].id for t in spec.tags),
            groups=frozenset(labels["groups"][g].id for g in spec.groups),
            comment=f"e2e fixture: {spec.behavior}",
            managed_by=FILE_OWNER if spec.name in FILE_MANAGED else API_MANAGED,
            collector_choices=_choices(seeded, spec, now),
            **_source(spec),
        ))  # fmt: skip
        seeded.devices[spec.name] = device
        seeded.specs[spec.name] = spec
        for iface_spec in spec.interfaces:
            key = f"{spec.name}/{iface_spec.name}"
            seeded.interfaces[key] = uow.interfaces.add(_interface(device, iface_spec, now))
            seeded.iface_specs[key] = iface_spec


def seed_metadata(
    state_dir: Path, opened_at: datetime, *, devices: tuple[DeviceSpec, ...] = DEVICES,
    sites: SitePlan = SITES,
) -> Seeded:  # fmt: skip
    """Store the whole fleet and one open identity review on ``dist1``.

    Args:
        state_dir: The install's state directory (``metadata.db`` is migrated).
        opened_at: When the review was opened (UTC).
        devices: The planned devices.
        sites: The planned sites.

    Returns:
        Seeded: The stored records.

    Raises:
        None
    """
    seeded = Seeded()
    store = SqliteMetadataStore(state_dir / METADATA_FILE)
    try:
        with sqlite_uow_factory(store)() as uow:
            labels = _labels(uow, seeded, sites)
            _devices(uow, seeded, labels, devices, opened_at)
            dist1 = seeded.devices["dist1"]
            candidates = (
                seeded.interfaces["dist1/Te0/0/5"].id,
                seeded.interfaces["dist1/Te0/0/6"].id,
            )
            case = uow.reviews.add(review(dist1.id, candidates, opened_at=opened_at))
            seeded.reviews.append(str(case.id))
            uow.commit()
    finally:
        store.close()
    return seeded
