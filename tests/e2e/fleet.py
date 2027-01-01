"""The end-to-end fleet: devices, interfaces, and how each one behaves (WEB-T01, WEB-T03, WEB-T11).

One fixed plan feeds both the metadata seed and the telemetry seed, so the
Playwright suite can name what it expects:

- every status bucket (UI-005, WEB-T01): ``branch3`` is Down (ICMP
  unreachable since ``DOWN_SINCE`` minutes), ``branch9`` is stale (last poll 15 minutes
  ago, "Unknown — no fresh observation"), ``branch7`` has packet loss, six devices are OK
  (``access2`` sorts before ``access10``: natural order), ``lab-sw`` is
  disabled, and ``old-rtr`` is retired (hidden unless asked for);
- ``core1`` has 30 interfaces (UI-006, UI-016, UI-017, WEB-T03, WEB-T11):
  two sticky (``Te1/0/1``, ``Te1/0/2``; Primary by their description, E.42), two WAN
  circuits (``Gi0/0/1`` ACME with unequal rates, ``Gi0/0/2`` Globex with equal ones), one
  High priority (``Gi0/0/3``) and one Primary (``Gi0/0/4``), and 24
  ordinary ``Gi1/0/1`` to ``Gi1/0/24``;
- ``edge-a``'s WAN circuit has a port speed of 1000 Mb/s and an upload rate of 40, so its
  blank download rate is the port speed (E.41 #12);
- ``dist1`` carries an open identity review for ``ifIndex`` 5. Its ``Gi0/0/5`` lost its link and
  its ``Gi0/0/6`` was shut by a person, both watched (E.56), and it was in maintenance for
  ``MAINTENANCE_MINUTES`` (E.56 #13).

Addresses are documentation ranges (RFC 5737); names are invented.

Dependencies:
    dataclasses: The plan records.
    vakr.domain.enums: The circuit types and tiers.

Example:
    >>> [d.name for d in DEVICES if d.behavior == "down"]
    ['branch3']
"""

from dataclasses import dataclass, field

from vakr.domain.collector_choice import CollectorMode
from vakr.domain.enums import CircuitType, InterestClass

OK, DOWN, LOSS, STALE, DISABLED, RETIRED = "ok", "down", "loss", "stale", "disabled", "retired"
FELL, SLOW = "fell", "slow"
"""Behaviours of the scenario ``campus``: Down since a while ago, and far slower than usual."""
POLLED = frozenset({OK, DOWN, LOSS, FELL, SLOW})
"""Behaviours the fixture collector keeps polling, so their state never decays."""
DOWN_SINCE = 25
"""Minutes since a ``down`` device lost its first ping; it answered every poll before that."""
MAINTENANCE_MINUTES = range(36, 46)
"""Offsets (minutes before the anchor) at which ``dist1`` was in maintenance and gave no answer."""


@dataclass(frozen=True, slots=True)
class IfaceSpec:
    """One planned interface.

    Attributes:
        name: ``ifName``.
        if_index: ``ifIndex``.
        alias: ``ifAlias``.
        sticky: Pinned to the top (``sticky``).
        wan: A WAN circuit.
        tier: The mark (META-011), or ``None``. A keyword in ``alias`` counts too (E.42).
        carrier: Carrier.
        circuit: Circuit ID.
        enterprise: Enterprise circuit ID.
        circuit_type: What kind of circuit it is.
        port_mbps: The circuit's port speed, Mbit/s.
        down_mbps: Download rate, into the interface, Mbit/s.
        up_mbps: Upload rate, out of the interface, Mbit/s.
        speed_mbps: ``ifHighSpeed``.
        history_h: Hours of native samples to seed.
        mac: ``ifPhysAddress``.
        addresses: IP interface addresses.
        errors: Inbound errors in every sample, so error rankings always have a row.
        drops: Outbound packets dropped in every sample; ``None`` drops five for each error.
        drops_since_h: Hours of samples that have drops; older ones are from the release before.
        counts_drops: Whether the device has the two counters of drops (E.57).
        down_min: Minutes since the port lost its link or was shut; 0 for one that is up. It has
            no sample after that, because vakr reads the traffic of ports that are up alone.
        shut: A person shut the port (admin down), and it did not lose its link.
        outage: Minutes before the anchor at which its link was down; it came back after that. No
            sample then, and a status record at either end.
        busier: Minutes before the anchor at which it carries a third more, for another circuit.
    """

    name: str
    if_index: int
    alias: str = ""
    sticky: bool = False
    wan: bool = False
    tier: InterestClass | None = None
    carrier: str | None = None
    circuit: str | None = None
    enterprise: str | None = None
    circuit_type: CircuitType | None = None
    port_mbps: int | None = None
    down_mbps: int | None = None
    up_mbps: int | None = None
    speed_mbps: int = 1000
    history_h: int = 6
    mac: str | None = None
    addresses: tuple[str, ...] = ()
    errors: int = 0
    drops: int | None = None
    drops_since_h: int = 24
    counts_drops: bool = True
    down_min: int = 0
    shut: bool = False
    outage: range = range(0)
    busier: range = range(0)


@dataclass(frozen=True, slots=True)
class DeviceSpec:
    """One planned device.

    Attributes:
        name: Display name.
        address: Poll address.
        behavior: ``ok``, ``down``, ``loss``, ``stale``, ``disabled``, ``retired``, ``fell``, or
            ``slow``.
        site: Site code, or ``None``.
        tags: Tag names.
        groups: Group names.
        interfaces: Planned interfaces.
        kind: The type of its model that hirdir gives, or ``None`` (E.60 #17).
        delay_us: Added to each reply, so that the lines of several devices differ.
        history_h: Hours of polls of a device that answers.
        choices: What a person chose, the oldest first: a collector's position, its mode, and the
            minutes before the anchor at which it was chosen (MPOS-009).
    """

    name: str
    address: str
    behavior: str
    site: str | None = None
    tags: tuple[str, ...] = ()
    groups: tuple[str, ...] = ()
    interfaces: tuple[IfaceSpec, ...] = field(default_factory=tuple)
    kind: str | None = None
    delay_us: int = 0
    history_h: int = 1
    choices: tuple[tuple[str, CollectorMode, int], ...] = ()


REGIONS = (
    ("Americas", "AMER", None),
    ("Central", None, "Americas"),
    ("North", None, "Central"),
    ("Europe", "EU", None),
    ("North America", None, None),
    ("United States", None, "North America"),
    ("Midwest", None, "United States"),
    ("Illinois", None, "Midwest"),
)
"""Name, code, and the region it is inside, parents first (META-014). ``North`` is empty.
``Illinois`` has a path as long as real ones are, which no page may be too narrow for (UI-011)."""
SITES = (
    ("Dallas DC1", "DAL1", "America/Chicago", "Central"),
    ("Austin", "AUS1", None, None),
    ("Frankfurt", "FRA1", "Europe/Berlin", "Europe"),
    ("Depot", None, None, "Americas"),
    ("Chicago Data Center 1", "CHI1", "America/Chicago", "Illinois"),
)
"""Name, code, site time zone, and region. Frankfurt differs from the display zone (TIME-003),
Austin is in no region, and Depot has no code (META-015). Depot and Chicago have no device."""
TAGS = ("wan", "core")
GROUPS = ("backbone", "branches")
COLLECTORS = ("east", "west")
"""``east`` is the local collector and stays healthy; ``west`` stopped reporting (WEB-T07)."""


def _core1_interfaces() -> tuple[IfaceSpec, ...]:
    """Plan ``core1``'s 30 interfaces.

    Args:
        None

    Returns:
        tuple[IfaceSpec, ...]: WAN, High priority, Primary, two sticky uplinks (Primary by
        their description), then 24 ordinary ports.

    Raises:
        None
    """
    special = (
        IfaceSpec("Gi0/0/1", 1, "ACME internet", wan=True, carrier="ACME", circuit="ACME-1001",
                  enterprise="WAN-0042", circuit_type=CircuitType.INTERNET, down_mbps=500,
                  up_mbps=50, history_h=24, mac="00:00:5e:00:53:11",
                  addresses=("192.0.2.1/30",)),
        IfaceSpec("Gi0/0/2", 2, "Globex MPLS", wan=True, carrier="Globex", circuit="GLX-2002",
                  down_mbps=200, up_mbps=200, history_h=24, addresses=("198.51.100.1/30",),
                  drops=120_000, drops_since_h=12),
        IfaceSpec("Gi0/0/3", 3, "server farm", tier=InterestClass.HIGH, counts_drops=False),
        IfaceSpec("Gi0/0/4", 4, "storage", tier=InterestClass.PRIMARY),
        IfaceSpec("Te1/0/1", 101, "core uplink A", sticky=True, speed_mbps=10000),
        IfaceSpec("Te1/0/2", 102, "core uplink B", sticky=True, speed_mbps=10000),
    )  # fmt: skip
    ports = tuple(IfaceSpec(f"Gi1/0/{n}", 200 + n, f"access port {n}", errors=2 if n == 5 else 0)
                  for n in range(1, 25))  # fmt: skip
    return special + ports


def _small(names: tuple[str, ...], wan: IfaceSpec | None = None) -> tuple[IfaceSpec, ...]:
    """Plan a few ordinary interfaces, optionally after one WAN circuit.

    Args:
        names: ``ifName`` values.
        wan: A WAN circuit to put first.

    Returns:
        tuple[IfaceSpec, ...]: The interfaces.

    Raises:
        None
    """
    plain = tuple(IfaceSpec(n, i + 10, history_h=1) for i, n in enumerate(names))
    return ((wan,) if wan else ()) + plain


DIST1_INTERFACES = (
    IfaceSpec("Te0/0/5", 5, "uplink", history_h=1, addresses=("192.0.2.9/31",)),
    IfaceSpec("Te0/0/6", 6, "uplink spare", history_h=1),
    *_small(("Gi0/0/1", "Gi0/0/2", "Gi0/0/3", "Gi0/0/4")),
    IfaceSpec("Gi0/0/5", 20, "storage replica", tier=InterestClass.PRIMARY, history_h=1,
              down_min=40),
    IfaceSpec("Gi0/0/6", 21, "old storage", tier=InterestClass.PRIMARY, history_h=1,
              down_min=50, shut=True),
)  # fmt: skip
EDGE_WAN = IfaceSpec("Gi0/0/0", 1, "Globex branch", wan=True, carrier="Globex", circuit="GLX-77",
                     port_mbps=1000, up_mbps=40, history_h=1)  # fmt: skip

DEVICES = (
    DeviceSpec(
        "core1",
        "192.0.2.10",
        OK,
        "DAL1",
        ("core",),
        ("backbone",),
        _core1_interfaces(),
        history_h=24,
    ),
    DeviceSpec("dist1", "192.0.2.11", OK, "DAL1", ("core",), ("backbone",), DIST1_INTERFACES),
    DeviceSpec("edge-a", "192.0.2.20", OK, "AUS1", ("wan",), (), _small(("Gi0/0/1",), EDGE_WAN)),
    DeviceSpec("edge-b", "192.0.2.21", OK, "FRA1", ("wan",), (), _small(("Gi0/0/0", "Gi0/0/1"))),
    DeviceSpec("access2", "192.0.2.30", OK, "AUS1", (), (), _small(("Gi1/0/1", "Gi1/0/2"))),
    DeviceSpec("access10", "192.0.2.31", OK, "AUS1", (), (), _small(("Gi1/0/1", "Gi1/0/2"))),
    DeviceSpec("branch3", "198.51.100.3", DOWN, "AUS1", ("wan",), ("branches",)),
    DeviceSpec("branch7", "198.51.100.7", LOSS, "AUS1", ("wan",), ("branches",)),
    DeviceSpec("branch9", "198.51.100.9", STALE, "AUS1", (), ("branches",)),
    DeviceSpec("lab-sw", "203.0.113.5", DISABLED),
    DeviceSpec("old-rtr", "203.0.113.6", RETIRED),
)
"""The whole fleet, inserted in this (deliberately unsorted) order."""

FILE_MANAGED = frozenset({"edge-b", "edge-b/Gi0/0/1", "Frankfurt", "Europe"})
"""Records ``inventory.toml`` manages (a device, one claimed interface, the ``Frankfurt``
site and its region), for the manual-entry pages' read-only state (META-008, E.37); every other
record is API-managed."""

EXPECTED_ORDER = ("branch3", "branch9", "branch7", "access2", "access10", "core1", "dist1",
                  "edge-a", "edge-b", "lab-sw")  # fmt: skip
"""Default device-list order (7.7, E.2 severity, natural names); ``old-rtr`` is hidden."""
