"""Inventory records: devices and sites (blueprint 7.1).

These are the things an operator configures. Each record has an immutable
UUID that never depends on a hostname or address (META-001), an integer
``version`` for optimistic concurrency (DB-003), and a ``ManagedBy`` that says
whether a configuration file or the API owns it (META-008). Records are
frozen: an edit produces a new record that a repository stores with the
version check.

This module is also the import point for the rest of the inventory model:
``ManagedBy`` (``vakr.domain.ownership``), ``Tag``, ``Group``, and
``Collector`` (``vakr.domain.catalog``) are re-exported here. Interfaces
live in ``vakr.domain.interfaces``.

Dependencies:
    dataclasses: Frozen, slotted records with ``__post_init__`` invariants.
    vakr.domain.checks, addressing, timestamps: Shared invariant checks.

Safety:
    A device names its SNMP credential by reference only (SEC-001); the
    secret itself never enters a domain record, a repr, or storage.

Example:
    >>> from datetime import UTC, datetime
    >>> from vakr.domain.ids import DeviceId, new_id
    >>> now = datetime(2026, 10, 20, tzinfo=UTC)
    >>> d = Device(new_id(DeviceId), "core1", "192.0.2.1", API_MANAGED, now, now)
    >>> d.admin_state, d.version
    (<AdminState.ENABLED: 'enabled'>, 1)
"""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from vakr.domain.addressing import require_poll_address
from vakr.domain.catalog import Collector, Group, Tag
from vakr.domain.checks import (
    require_bool,
    require_enum,
    require_instance,
    require_int,
    require_name,
    require_one_each,
    require_order,
    require_text,
    require_uuid,
    require_uuid_set,
)
from vakr.domain.collector_choice import CollectorChoice, CollectorMode
from vakr.domain.enums import AddressFamily, AdminState, ReachabilityStrategy
from vakr.domain.ids import CollectorId, DeviceId, GroupId, RegionId, SiteId, TagId
from vakr.domain.ownership import API_MANAGED, RECORD_FIXED_FIELDS, ManagedBy, require_record
from vakr.domain.source import FromSource, marked, stricter
from vakr.domain.timestamps import require_utc

__all__ = [
    "API_MANAGED",
    "DEVICE_FIXED_FIELDS",
    "RECORD_FIXED_FIELDS",
    "Collector",
    "Device",
    "Group",
    "ManagedBy",
    "Site",
    "Tag",
]

DEVICE_FIXED_FIELDS = ("id", "managed_by", "created_at")
"""Fields ``DeviceRepository.update`` may never change."""


@dataclass(frozen=True, slots=True)
class Site:
    """A place devices live, for browsing and dashboards (META-006).

    Attributes:
        id: Immutable site UUID.
        name: Display name; unique in its region, compared exactly.
        code: Optional short code such as ``DAL1``; unique among all sites without
            regard to case (META-015).
        managed_by: Owning source.
        region_id: The region it is in, if any (META-014).
        time_zone: Optional IANA zone name, information only: times are
            shown in the master time zone (TIME-003, ADR-039).
        description: Free-form text.
        tags: Tags applied to the site.
        version: Optimistic-concurrency version.
        retired: Removed by an admin: the soft delete (META-009, E.37). It keeps
            its name; no device may name it.
        hid: The key of the same site in hirdir, if it is known (META-016).
    """

    id: SiteId
    name: str
    code: str | None
    managed_by: ManagedBy
    region_id: RegionId | None = None
    time_zone: str | None = None
    description: str = ""
    tags: frozenset[TagId] = frozenset()
    version: int = 1
    retired: bool = False
    hid: UUID | None = None

    def __post_init__(self) -> None:
        """Validate the site.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field breaks its rule.
        """
        require_uuid(self.id, "id")
        require_name(self.name, "name")
        require_name(self.code, "code", optional=True)
        require_uuid(self.region_id, "region_id", optional=True)
        require_name(self.time_zone, "time_zone", optional=True)
        require_text(self.description, "description")
        require_uuid_set(self.tags, "tags")
        require_bool(self.retired, "retired")
        require_uuid(self.hid, "hid", optional=True)
        require_record(self.version, self.managed_by)


@dataclass(frozen=True, slots=True)
class Device:
    """A monitored network device (META-001, META-003, META-005).

    Attributes:
        id: Immutable device UUID, independent of name and address.
        name: Unique display name; the natural key.
        poll_address: Canonical IP literal or DNS name to poll.
        managed_by: Owning source.
        created_at: When the record was created (UTC).
        updated_at: When the record last changed (UTC).
        address_family: Preferred family when a name resolves to both.
        site_id: Site the device belongs to, if any.
        own_admin_state: vakr's own state, a running status that a person sets (7.5, ADR-040).
            ``admin_state`` is the one that counts (META-021).
        poll_interval_s: Per-device poll interval override, in seconds.
        discovery_interval_s: Per-device rediscovery interval override, in seconds.
        reachability: Per-device ICMP/SNMP gating override.
        credential_ref: Name of the SNMP credential to use; never the secret.
        comment: Free-form operator comment.
        tags: Operator tags.
        groups: Explicit group memberships.
        version: Optimistic-concurrency version.
        hid: The key of the same device in hirdir, if it is known (META-016).
        from_source: What only an inventory source fills; empty without one.
        collector_choices: What a person chose for a collector, at most one each (MPOS-009).
            Read it by ``choice_at`` and ``mode_at``.
    """

    id: DeviceId
    name: str
    poll_address: str
    managed_by: ManagedBy
    created_at: datetime
    updated_at: datetime
    address_family: AddressFamily | None = None
    site_id: SiteId | None = None
    own_admin_state: AdminState = AdminState.ENABLED
    poll_interval_s: int | None = None
    discovery_interval_s: int | None = None
    reachability: ReachabilityStrategy | None = None
    credential_ref: str | None = None
    comment: str = ""
    tags: frozenset[TagId] = frozenset()
    groups: frozenset[GroupId] = frozenset()
    version: int = 1
    hid: UUID | None = None
    from_source: FromSource = field(default_factory=FromSource)
    collector_choices: tuple[CollectorChoice, ...] = ()

    def __post_init__(self) -> None:
        """Validate the device.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field breaks its rule.
        """
        require_uuid(self.id, "id")
        require_name(self.name, "name")
        require_enum(self.address_family, AddressFamily, "address_family", optional=True)
        require_poll_address(self.poll_address, self.address_family)
        require_uuid(self.site_id, "site_id", optional=True)
        require_enum(self.own_admin_state, AdminState, "admin_state")
        require_int(self.poll_interval_s, "poll_interval_s", minimum=1, optional=True)
        require_int(self.discovery_interval_s, "discovery_interval_s", minimum=1, optional=True)
        require_enum(self.reachability, ReachabilityStrategy, "reachability", optional=True)
        require_name(self.credential_ref, "credential_ref", optional=True)
        require_text(self.comment, "comment")
        require_uuid_set(self.tags, "tags")
        require_uuid_set(self.groups, "groups")
        require_utc(self.created_at, "created_at")
        require_utc(self.updated_at, "updated_at")
        require_order(self.created_at, self.updated_at, "updated_at")
        require_uuid(self.hid, "hid", optional=True)
        require_instance(self.from_source, FromSource, "from_source")
        require_one_each(self.collector_choices, CollectorChoice, "collector", "collector_choices")
        require_record(self.version, self.managed_by)

    def choice_at(self, collector_id: CollectorId) -> CollectorChoice | None:
        """Return what a person chose for one collector.

        Args:
            collector_id: The collector.

        Returns:
            CollectorChoice | None: The choice with its time; ``None`` when nobody chose.

        Raises:
            None
        """
        return next((c for c in self.collector_choices if c.collector == collector_id), None)

    def mode_at(self, collector_id: CollectorId) -> CollectorMode:
        """Return what one collector asks of the device; its state goes before this (MPOS-009).

        Args:
            collector_id: The collector.

        Returns:
            CollectorMode: The mode; On when nobody chose.

        Raises:
            None
        """
        choice = self.choice_at(collector_id)
        return CollectorMode.ON if choice is None else choice.mode

    @property
    def admin_state(self) -> AdminState:
        """The state that counts: the most restrictive polling of the two layers (ADR-040).

        Args:
            None

        Returns:
            AdminState: The state.

        Raises:
            None
        """
        return stricter(self.own_admin_state, self.from_source.admin_state)

    @property
    def in_maintenance(self) -> bool:
        """The Maintenance mark: either layer says Maintenance (E.45 #1).

        Args:
            None

        Returns:
            bool: Whether polls carry the ``MAINTENANCE`` flag and the status says Maintenance.

        Raises:
            None
        """
        return marked(self.own_admin_state, self.from_source.admin_state)

    @property
    def polled_as(self) -> tuple[str, UUID | None]:
        """The address and the hirdir key: a new one of either may be new hardware (E.46 #39).

        Args:
            None

        Returns:
            tuple[str, UUID | None]: ``(poll_address, hid)``.

        Raises:
            None
        """
        return self.poll_address, self.hid
