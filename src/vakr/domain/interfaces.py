"""Logical interfaces, their annotations, and identity history (7.1, META-002, IFID-005).

An interface's identity is an application UUID, never its ``ifIndex``: a
router reload can renumber every port, and history must follow the circuit,
not the number (invariant 6). Fields fall into groups with different writers:

- *observed* attributes come from SNMP discovery (``if_index``, names, MAC,
  speeds, addresses, the tags, tier and flags of the description's keywords),
  or from the collector's rules (``rule_interest``, E.52), and change only
  through ``InterfaceRepository.update_observed``;
- *owned* fields are the operator's (comment, tags, annotation) and change
  only through ``InterfaceRepository.update`` with an ownership check;
- ``lifecycle`` and ``inactive_since`` (LIFE-003) change together, through ``set_lifecycle``
  alone. Retiring keeps every observation and history entry (META-009).

Dependencies:
    dataclasses: Frozen, slotted records with ``__post_init__`` invariants.
    vakr.domain.checks, addressing, circuits, timestamps: Shared invariant checks.
    vakr.domain.interest: The tier that counts (E.42).

Safety:
    No field holds credentials. Descriptions are operator-visible text.

Example:
    >>> a = InterfaceAnnotation(interest=InterestClass.PRIMARY, is_wan_circuit=True)
    >>> a.interest, a.sticky
    (<InterestClass.PRIMARY: 'primary'>, False)
"""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from vakr.domain.addressing import require_interface_addresses, require_mac
from vakr.domain.checks import (
    require_bool,
    require_enum,
    require_instance,
    require_int,
    require_name,
    require_order,
    require_text,
    require_uuid,
    require_uuid_set,
)
from vakr.domain.circuits import require_rate
from vakr.domain.enums import InterestClass, InterfaceLifecycle
from vakr.domain.errors import ValidationError
from vakr.domain.ids import DeviceId, InterfaceId, SiteId, TagId
from vakr.domain.interest import FromDescription, effective_interest, on_wan_page, require_rank
from vakr.domain.ownership import ManagedBy, require_record
from vakr.domain.timestamps import require_optional_utc, require_utc

MAX_IF_INDEX = 2_147_483_647  # IF-MIB InterfaceIndex is 1..2^31-1

INTERFACE_OBSERVED_FIELDS = (
    "if_index", "if_name", "if_descr", "if_alias", "if_type", "mac", "if_speed", "if_high_speed",
    "addresses", "description_tags", "from_description", "rule_interest",
)  # fmt: skip
"""Fields that discovery writes through ``update_observed``."""

INTERFACE_OWNED_FIELDS = ("comment", "tags", "annotation")
"""Fields the owning source writes through ``update``."""

INTERFACE_LIFECYCLE_FIELDS = ("lifecycle", "inactive_since")
"""Fields only ``set_lifecycle`` writes, always together."""

INTERFACE_FIXED_FIELDS = ("id", "device_id", "managed_by", "created_at",
                          *INTERFACE_LIFECYCLE_FIELDS)  # fmt: skip
"""Fields neither ``update`` nor ``update_observed`` may change."""

INACTIVE_STATES = frozenset({InterfaceLifecycle.INACTIVE, InterfaceLifecycle.STALE})
"""States with a running or expired stale clock, so with an ``inactive_since``."""

CIRCUIT_MARKS = ("is_wan_circuit", "carrier", "carrier_circuit_id", "enterprise_circuit_id",
                 "circuit_type", "port_bps", "down_bps", "up_bps", "circuit_hid")  # fmt: skip
"""Fields of an annotation that say the interface carries a circuit (E.45 #19)."""

IGNORE_REFUSED = "it carries a circuit, so it can't be ignored: the WAN rates need it"
"""Why an interface with a circuit stays polled (E.45 #19)."""


@dataclass(frozen=True, slots=True)
class InterfaceAnnotation:
    """Operator metadata about what an interface is for (META-007, META-011).

    Attributes:
        interest: The tier a person or the file marked it with, or ``None`` when
            not marked. ``Interface.interest`` is the tier that counts (E.42).
        sticky: Keep monitoring even when discovery stops seeing it.
        is_wan_circuit: The interface is a WAN circuit (``wan_circuit`` in files).
        not_wan_circuit: A person said it is not a WAN circuit, whatever a keyword says (E.48).
        carrier: ISP or carrier name.
        carrier_circuit_id: Carrier circuit ID.
        enterprise_circuit_id: The enterprise's own circuit ID; both ends may share one.
        circuit_type: What kind of circuit it is. A person picks a ``CircuitType``;
            a source may give another text (E.43).
        port_bps: The circuit's port speed, bits per second.
        down_bps: Download rate, for inbound traffic, bits per second.
        up_bps: Upload rate, for outbound traffic, bits per second. A blank rate
            stays blank here; views take the port speed (E.41 decision 12).
        capacity_override_bps: Capacity to use instead of ``ifSpeed``.
        site_override: Site for this interface when it differs from the device's.
        public_dashboard: Eligible for public dashboards (invariant 12).
        display_rank: A person's number: lower comes first inside its tier (E.49).
        circuit_hid: The circuit's key in hirdir. Set only while hirdir decides the
            circuit's fields (META-016, META-020).
        carrier_hid: The carrier's key in hirdir.
    """

    interest: InterestClass | None = None
    sticky: bool = False
    is_wan_circuit: bool = False
    not_wan_circuit: bool = False
    carrier: str | None = None
    carrier_circuit_id: str | None = None
    enterprise_circuit_id: str | None = None
    circuit_type: str | None = None
    port_bps: int | None = None
    down_bps: int | None = None
    up_bps: int | None = None
    capacity_override_bps: int | None = None
    site_override: SiteId | None = None
    public_dashboard: bool = False
    display_rank: int | None = None
    circuit_hid: UUID | None = None
    carrier_hid: UUID | None = None

    def __post_init__(self) -> None:
        """Validate the annotation.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field breaks its rule, or it is ignored and carries a circuit.
        """
        require_enum(self.interest, InterestClass, "interest", optional=True)
        for flag in ("sticky", "is_wan_circuit", "not_wan_circuit", "public_dashboard"):
            require_bool(getattr(self, flag), flag)
        if self.is_wan_circuit and self.not_wan_circuit:
            raise ValidationError("a WAN circuit can't be marked not one", field="not_wan_circuit")
        for name in ("carrier", "carrier_circuit_id", "enterprise_circuit_id", "circuit_type"):
            require_name(getattr(self, name), name, optional=True)
        for rate in ("port_bps", "down_bps", "up_bps"):
            require_rate(getattr(self, rate), rate)
        require_int(self.capacity_override_bps, "capacity_override_bps", minimum=1, optional=True)
        require_rank(self.display_rank, "display_rank")
        for key in ("site_override", "circuit_hid", "carrier_hid"):
            require_uuid(getattr(self, key), key, optional=True)
        if self.carrier_hid is not None and self.circuit_hid is None:
            raise ValidationError("a carrier's key needs its circuit's", field="carrier_hid")
        if self.interest is InterestClass.IGNORED and self.carries_circuit:
            raise ValidationError(IGNORE_REFUSED, field="interest")

    @property
    def carries_circuit(self) -> bool:
        """Whether it is a WAN circuit or holds a circuit's fields (E.45 #19).

        Args:
            None

        Returns:
            bool: ``True`` when any of ``CIRCUIT_MARKS`` is set.

        Raises:
            None
        """
        return any(getattr(self, name) not in (None, False) for name in CIRCUIT_MARKS)


@dataclass(frozen=True, slots=True)
class Interface:
    """A logical interface with a persistent identity (META-002, META-004).

    Attributes:
        id: Immutable interface UUID, independent of ``ifIndex``.
        device_id: The device the interface belongs to; never changes.
        if_index: Currently observed ``ifIndex``, or ``None`` when not seen.
        if_name: ``ifName`` (may be empty on old agents).
        if_descr: ``ifDescr``.
        if_alias: ``ifAlias``, the operator description on the device.
        if_type: IANAifType number, if reported.
        mac: ``ifPhysAddress`` as lower-case colon hex, if any.
        if_speed: ``ifSpeed`` in bits per second, if reported.
        if_high_speed: ``ifHighSpeed`` in megabits per second, if reported.
        addresses: IP interface addresses such as ``10.0.0.1/30``.
        lifecycle: Interface lifecycle state (LIFE-001).
        managed_by: Owner of the operator fields.
        created_at: When the identity was created (UTC).
        updated_at: When the record last changed (UTC).
        comment: Free-form operator comment.
        tags: Tags added in vakr; never removed by a description change (META-013).
        description_tags: Tags derived from ``ifAlias`` keywords (META-012).
        annotation: Operator circuit and interest metadata.
        from_description: What the keywords in ``ifAlias`` say (META-012).
        rule_interest: The tier that policy rules give, or ``None`` (META-012, E.52).
        inactive_since: Start of the unbroken INACTIVE/STALE period (UTC); set
            exactly while ``lifecycle`` is INACTIVE or STALE (LIFE-003).
        version: Optimistic-concurrency version.
    """

    id: InterfaceId
    device_id: DeviceId
    if_index: int | None
    if_name: str
    if_descr: str
    if_alias: str
    lifecycle: InterfaceLifecycle
    managed_by: ManagedBy
    created_at: datetime
    updated_at: datetime
    if_type: int | None = None
    mac: str | None = None
    if_speed: int | None = None
    if_high_speed: int | None = None
    addresses: tuple[str, ...] = ()
    comment: str = ""
    tags: frozenset[TagId] = frozenset()
    description_tags: frozenset[TagId] = frozenset()
    annotation: InterfaceAnnotation = field(default_factory=InterfaceAnnotation)
    from_description: FromDescription = field(default_factory=FromDescription)
    rule_interest: InterestClass | None = None
    inactive_since: datetime | None = None
    version: int = 1

    def __post_init__(self) -> None:
        """Validate the interface.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field breaks its rule.
        """
        require_uuid(self.id, "id")
        require_uuid(self.device_id, "device_id")
        require_int(self.if_index, "if_index", minimum=1, maximum=MAX_IF_INDEX, optional=True)
        for name in ("if_name", "if_descr", "if_alias", "comment"):
            require_text(getattr(self, name), name)
        require_enum(self.lifecycle, InterfaceLifecycle, "lifecycle")
        require_int(self.if_type, "if_type", minimum=1, optional=True)
        require_mac(self.mac, "mac")
        require_int(self.if_speed, "if_speed", minimum=0, optional=True)
        require_int(self.if_high_speed, "if_high_speed", minimum=0, optional=True)
        require_interface_addresses(self.addresses, "addresses")
        require_uuid_set(self.tags, "tags")
        require_uuid_set(self.description_tags, "description_tags")
        require_instance(self.annotation, InterfaceAnnotation, "annotation")
        require_instance(self.from_description, FromDescription, "from_description")
        require_enum(self.rule_interest, InterestClass, "rule_interest", optional=True)
        require_utc(self.created_at, "created_at")
        require_utc(self.updated_at, "updated_at")
        require_order(self.created_at, self.updated_at, "updated_at")
        require_optional_utc(self.inactive_since, "inactive_since")
        if (self.lifecycle in INACTIVE_STATES) != (self.inactive_since is not None):
            raise ValidationError(
                "inactive_since is set exactly while an interface is inactive or stale",
                field="inactive_since",
            )
        require_record(self.version, self.managed_by)

    @property
    def interest(self) -> InterestClass:
        """The tier that counts: the mark, a keyword, a rule, else Other (E.42 #2, E.48, E.52).

        Args:
            None

        Returns:
            InterestClass: The tier; a keyword never ignores a circuit (E.48 #21).

        Raises:
            None
        """
        a, said = self.annotation, self.from_description.interest
        circuit = said is InterestClass.IGNORED and a.carries_circuit  # read only when it counts
        return effective_interest(a.interest, said, self.rule_interest, circuit=circuit)

    @property
    def on_wan_page(self) -> bool:
        """Whether the WAN page lists it: a mark, else a keyword not overruled (E.48 #21, #23).

        Args:
            None

        Returns:
            bool: ``True`` when the WAN page lists it.

        Raises:
            None
        """
        a, ignored = self.annotation, self.interest is InterestClass.IGNORED
        return on_wan_page(a.is_wan_circuit, a.not_wan_circuit, self.from_description, ignored)
