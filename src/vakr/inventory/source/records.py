"""The records of a bundle that vakr takes (META-016, META-017, blueprint E.43).

Keys are the producer's, as text. In a bundle that passed
``bundle.check_pull`` each ``id`` is the record's ``hid``, and so is every
reference. The locations and the clusters of a bundle are not here: vakr
doesn't take them yet. A device's declared hardware is (ADR-038).

``given`` names the fields that the bundle gives, of those that may be left
out. It tells two blanks apart (E.43 #4): a field that is ``None`` and given
was ``null``, and clears vakr's value; one that is ``None`` and not given says
nothing, and vakr's value stays.

``record_status``, ``form``, ``admin_state``, a registration's ``status`` and a
tombstone's ``reason`` are words of the shared format. One that vakr doesn't
know is kept as it is, so that the plan can list the record (E.43 #3).

Dependencies:
    dataclasses, datetime, decimal: Frozen records, moments and exact rates.

Safety:
    Text is as another system wrote it, checked for its length alone. A name
    may hold a control character: what stores or shows it applies vakr's rules.

Example:
    >>> region = SourceRegion("r1", None, "East", given=frozenset({"code"}))
    >>> region.code is None and "code" in region.given  # null: clears the code
    True
"""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from vakr.domain.model_catalog import ModelCatalog
from vakr.inventory.source.declared import SourceHardware


@dataclass(frozen=True, slots=True)
class SourceRegion:
    """A region.

    Attributes:
        id: The producer's key.
        hid: hirdir's key, where the producer knows it.
        name: Its name.
        code: Its short code.
        parent_id: The region it is in.
        record_status: ``draft``, ``active`` or ``retired``; left out means active.
        given: ``code``, ``parent_id``: those that the bundle gives.
    """

    id: str
    hid: str | None
    name: str
    code: str | None = None
    parent_id: str | None = None
    record_status: str | None = None
    given: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class SourceSite:
    """A site.

    Attributes:
        id: The producer's key.
        hid: hirdir's key, where the producer knows it.
        name: Its name.
        code: Its short code, which the format requires.
        region_id: The region it is in.
        time_zone: Its IANA zone, which this host may not know. The format takes no ``null``.
        record_status: As for a region.
        given: ``region_id``, ``time_zone``: those that the bundle gives.
    """

    id: str
    hid: str | None
    name: str
    code: str
    region_id: str | None = None
    time_zone: str | None = None
    record_status: str | None = None
    given: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class SourceOperator:
    """An operator: the key and the label, which is all that the format has of one.

    Attributes:
        id: The producer's key.
        hid: hirdir's key, where the producer knows it.
        label: Its short label.
    """

    id: str
    hid: str | None
    label: str


@dataclass(frozen=True, slots=True)
class Registration:
    """Whether one system was asked to watch a device, and what it answered.

    Attributes:
        system: The system, such as ``vakr``.
        status: ``pending``, ``registered``, ``not_reported`` or ``removed``.
        id: That system's own key for the device, once it reported one.
    """

    system: str
    status: str
    id: str | None = None


@dataclass(frozen=True, slots=True)
class SourceDevice:
    """A device.

    Attributes:
        id: The producer's key.
        hid: hirdir's key, where the producer knows it.
        name: Its name, which may repeat (E.43 #17).
        hostname: Its host name.
        fqdn: Its full DNS name.
        site_id: The site it is at.
        operator_id: The operator that runs it.
        operator: That operator's label; ``None`` too when a bundle of changes lacks it.
        form: ``single``, ``stack``, ``cluster`` or ``cluster_member``; left out means single.
        address: The management address that is marked primary.
        admin_state: hirdir's own state; ``None`` when it has none (E.43 #21).
        registrations: At most one for each system.
        replaces: The ``hid`` of each device before it, the newest first.
        record_status: As for a region.
        given: ``hostname``, ``fqdn``, ``site_id``, ``operator_id``, ``form``, ``address``,
            ``admin_state``: those that the bundle gives.
        hardware: What hirdir declares of its hardware, and of a stack's units (ADR-038).
    """

    id: str
    hid: str | None
    name: str
    hostname: str | None = None
    fqdn: str | None = None
    site_id: str | None = None
    operator_id: str | None = None
    operator: str | None = None
    form: str | None = None
    address: str | None = None
    admin_state: str | None = None
    registrations: tuple[Registration, ...] = ()
    replaces: tuple[str, ...] = ()
    record_status: str | None = None
    given: frozenset[str] = frozenset()
    hardware: SourceHardware = field(default_factory=SourceHardware)

    def registration(self, audience: str) -> Registration | None:
        """Return the registration with one system.

        Args:
            audience: The short name that vakr has in hirdir.

        Returns:
            Registration | None: The registration, if the bundle gives one.

        Raises:
            None
        """
        return next((r for r in self.registrations if r.system == audience), None)


@dataclass(frozen=True, slots=True)
class Port:
    """A device that a side of a circuit lands on.

    Attributes:
        device_id: The device.
        interface: Its interface as typed, or ``None`` when none is given.
    """

    device_id: str
    interface: str | None = None


@dataclass(frozen=True, slots=True)
class SourceCircuit:
    """A circuit. Download is what each interface it lands on receives, upload what it sends.

    Attributes:
        id: The producer's key.
        hid: hirdir's key, where the producer knows it.
        name: Its name.
        enterprise_circuit_id: The team's own ID for it.
        circuit_type: Its type, in the words of hirdir's own list (E.43 #27).
        carrier: The carrier's name.
        carrier_hid: The carrier's key in hirdir.
        carrier_circuit_id: The carrier's ID for it.
        port_mbps: The speed of its port in Mb/s; 0 was read as blank.
        down_mbps: The download rate; 0 was read as blank.
        up_mbps: The upload rate; 0 was read as blank.
        a: The devices that the A side lands on.
        z: The devices that the Z side lands on.
        record_status: As for a region.
        given: The fields from ``name`` to ``up_mbps`` that the bundle gives.
    """

    id: str
    hid: str | None
    name: str | None = None
    enterprise_circuit_id: str | None = None
    circuit_type: str | None = None
    carrier: str | None = None
    carrier_hid: str | None = None
    carrier_circuit_id: str | None = None
    port_mbps: Decimal | None = None
    down_mbps: Decimal | None = None
    up_mbps: Decimal | None = None
    a: tuple[Port, ...] = ()
    z: tuple[Port, ...] = ()
    record_status: str | None = None
    given: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class Tombstone:
    """The end of a record, of any kind that the format has.

    Attributes:
        entity: The kind, such as ``device`` or ``circuit``.
        id: The producer's key of the record.
        hid: hirdir's key of it.
        retired_at: When it ended.
        reason: ``retired``, ``replaced``, ``not_shared``, ``merged`` or ``deleted``;
            ``None`` when the bundle says nothing.
        replaced_by: The key of what took its place, which the bundle may not hold.
    """

    entity: str
    id: str
    hid: str | None
    retired_at: datetime
    reason: str | None = None
    replaced_by: str | None = None


@dataclass(frozen=True, slots=True)
class Bundle:
    """What vakr takes from one bundle, in the bundle's order.

    Attributes:
        producer: The system that wrote it, such as ``hirdir``.
        version: That system's release.
        generated_at: When it was written. An older bundle than the last applied is refused.
        mode: ``full``, or ``changes``.
        audience: The one reader it was written for, if any.
        regions: The regions; no region is inside itself.
        sites: The sites; no two have one code.
        operators: The operators.
        devices: The devices.
        circuits: The circuits.
        tombstones: What has ended.
        catalog: The model catalog; ``None`` when the bundle gives none (ADR-038 phase 1b),
            or when it is over a limit.
        catalog_over: Each list of the catalog that holds more than vakr takes, with its
            count and its limit; the pull keeps vakr's last copy (E.49 #5).
        unknown: At most 20 names of fields that the format doesn't have, such as
            ``devices.platform``, safe to log.
        contract_version: The version of the format that the producer wrote, such as ``1.1.0``.
    """

    producer: str
    version: str
    generated_at: datetime
    mode: str
    audience: str | None = None
    regions: tuple[SourceRegion, ...] = ()
    sites: tuple[SourceSite, ...] = ()
    operators: tuple[SourceOperator, ...] = ()
    devices: tuple[SourceDevice, ...] = ()
    circuits: tuple[SourceCircuit, ...] = ()
    tombstones: tuple[Tombstone, ...] = ()
    catalog: ModelCatalog | None = None
    catalog_over: tuple[tuple[str, int, int], ...] = ()
    unknown: tuple[str, ...] = ()
    contract_version: str = "1.0.0"
