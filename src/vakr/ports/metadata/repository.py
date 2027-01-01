"""Repository protocols for inventory and control records (blueprint 5.2, DB-001..003).

Every repository works inside a ``MetadataUnitOfWork``: changes become
visible to other units of work only on ``commit()`` (rule 4). The shared
behaviour every backend must reproduce, and the contract suites check:

- ``get`` / ``get_by_name`` return ``None`` when nothing matches;
- ``add`` requires ``version == 1`` and raises ``DuplicateError`` for a
  reused ID or natural key and ``NotFoundError`` for a missing referenced
  site, tag, group, or device;
- ``update`` raises, in this order, ``NotFoundError`` (no such record),
  ``OwnershipError`` (``vakr.domain.decides.permitted`` is false),
  ``ConflictError`` (``record.version != stored.version``), and
  ``ValidationError`` (a fixed field changed); on success it stores the
  record with ``version = stored.version + 1`` and returns what it stored;
- lists are pages in a stable order (below) with ``total`` filled in;
- nothing is ever hard-deleted: retiring is a state change (META-009).

Named records sort by ``(name, id)``; policies by ``(order, name, id)``;
interfaces by ``(device_id, if_name, id)``. Strings compare by Unicode code
point and UUIDs by their canonical text, so PostgreSQL must use
``COLLATE "C"`` for parity.

Dependencies:
    vakr.domain: Records, IDs, enums, and paging types.
    vakr.ports.metadata.base, filters: Generic protocols and list filters.

Safety:
    Repositories return domain records only; driver rows and row IDs never
    escape (rule 2, API-002).

``transfer_owner`` was added to interfaces with the M3 inventory loader (port
extension, E.26), and to regions, sites and devices for hirdir (E.43).

Example:
    >>> "get_by_name" in dir(DeviceRepository), "set_lifecycle" in dir(InterfaceRepository)
    (True, True)
"""

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol
from uuid import UUID

from vakr.domain.control import AuditEvent, CollectionPolicy, IdentityHistoryEntry
from vakr.domain.enums import AdminState, InterfaceLifecycle
from vakr.domain.ids import CollectorId, DeviceId, GroupId, InterfaceId, PolicyId, SiteId, TagId
from vakr.domain.interfaces import Interface
from vakr.domain.inventory import Collector, Device, Group, ManagedBy, Site, Tag
from vakr.domain.lifecycle import LifecycleTransition
from vakr.domain.paging import Page, PageRequest
from vakr.ports.metadata.base import EntityRepository, HandedOver, NamedRepository
from vakr.ports.metadata.filters import (
    AuditFilter,
    CollectorFilter,
    DeviceFilter,
    InterfaceFilter,
    NoFilter,
)


class DeviceRepository(NamedRepository[Device, DeviceId, DeviceFilter],
                       HandedOver[Device, DeviceId], Protocol):  # fmt: skip
    """Devices. Fixed fields: ``id``, ``managed_by``, ``created_at``."""

    def get_by_hid(self, hid: UUID) -> Device | None:
        """Find a device by its key in hirdir (META-016).

        Args:
            hid: The key.

        Returns:
            Device | None: The device in use with it, else a retired one, else ``None``.

        Raises:
            StorageError: If the store cannot be read.
        """
        ...

    def set_admin_state(
        self,
        device_id: DeviceId,
        state: AdminState,
        *,
        expected_version: int,
        writer: ManagedBy,
        at: datetime,
    ) -> Device:
        """Change a device's admin state; ``RETIRED`` is the soft delete (META-009).

        Args:
            device_id: The device.
            state: New admin state.
            expected_version: Version the caller read.
            writer: The source making the change.
            at: Change time (UTC), stored as ``updated_at``.

        Returns:
            Device: The stored device, with ``version`` incremented.

        Raises:
            NotFoundError: If the device does not exist.
            OwnershipError: If ``writer`` does not own the device.
            ConflictError: If ``expected_version`` is stale.
        """
        ...


class SiteRepository(EntityRepository[Site, SiteId, NoFilter], HandedOver[Site, SiteId],
                     Protocol):  # fmt: skip
    """Sites. Fixed fields: ``id``, ``managed_by``.

    The natural keys are the region and the name together, and the code where
    a site has one, without regard to case (META-015, E.41). So there is no
    ``get_by_name``: ``vakr.domain.references`` reads the text that names one.
    """


class TagRepository(NamedRepository[Tag, TagId, NoFilter], Protocol):
    """Tags (the tag half of 5.2's ``TagGroupRepository``)."""


class GroupRepository(NamedRepository[Group, GroupId, NoFilter], Protocol):
    """Groups (the group half of 5.2's ``TagGroupRepository``)."""


class PolicyRepository(NamedRepository[CollectionPolicy, PolicyId, NoFilter], Protocol):
    """Collection policies, listed in evaluation order ``(order, name, id)``."""


class CollectorRepository(NamedRepository[Collector, CollectorId, CollectorFilter], Protocol):
    """Collectors (polling positions).

    A list leaves out a retired one unless it is asked for (``CollectorFilter``). This is the
    one place that does, so no reader can forget it (MPOS-012).
    """


class InterfaceRepository(EntityRepository[Interface, InterfaceId, InterfaceFilter],
                          HandedOver[Interface, InterfaceId], Protocol):  # fmt: skip
    """Interfaces and their identity history.

    ``update`` is the operator path: only ``INTERFACE_OWNED_FIELDS`` may
    differ from the stored record. ``update_observed`` is the discovery path:
    only ``INTERFACE_OBSERVED_FIELDS`` (and ``updated_at``) may differ, and
    no ownership check applies because discovered attributes belong to no
    configuration source. ``set_lifecycle`` is the only way to change
    ``lifecycle`` and ``inactive_since``, so no other write moves the stale
    clock (LIFE-003).
    """

    def update_observed(self, interface: Interface) -> Interface:
        """Store discovered attributes (IFID-001, invariant 6).

        Args:
            interface: The record with new observed attributes; ``version`` is
                the version it was based on.

        Returns:
            Interface: The stored record, with ``version`` incremented.

        Raises:
            NotFoundError: If the interface or a description tag does not exist.
            ConflictError: If the record changed since ``interface.version``.
            ValidationError: If a field outside the observed set changed.
        """
        ...

    def set_lifecycle(
        self,
        interface_id: InterfaceId,
        lifecycle: InterfaceLifecycle,
        *,
        expected_version: int,
        at: datetime,
        inactive_since: datetime | None,
        transitions: Sequence[LifecycleTransition] = (),
    ) -> Interface:
        """Change an interface's lifecycle; history is always kept (LIFE-002).

        Args:
            interface_id: The interface.
            lifecycle: New lifecycle state.
            expected_version: Version the caller read.
            at: Change time (UTC), stored as ``updated_at``.
            inactive_since: Start of the unbroken INACTIVE/STALE period, as
                ``vakr.logic.lifecycle`` computed it; ``None`` for ACTIVE and RETIRED.
            transitions: The transitions that led here, oldest first, stored in
                the same unit of work; each interface keeps the newest
                ``MAX_TRANSITIONS`` (LIFE-006, E.51).

        Returns:
            Interface: The stored interface, with ``version`` incremented.

        Raises:
            NotFoundError: If the interface does not exist.
            ConflictError: If ``expected_version`` is stale.
            ValidationError: If ``inactive_since`` does not fit ``lifecycle``.
        """
        ...

    def append_identity_history(self, entry: IdentityHistoryEntry) -> None:
        """Record an identity decision (IFID-005).

        Args:
            entry: The decision; its interface must exist on ``entry.device_id``.

        Returns:
            None

        Raises:
            NotFoundError: If the interface does not exist.
            DuplicateError: If the entry ID is already used.
            ValidationError: If the interface belongs to another device.
        """
        ...

    def identity_history(
        self, interface_id: InterfaceId, page: PageRequest
    ) -> Page[IdentityHistoryEntry]:
        """List an interface's identity decisions, oldest first ``(decided_at, id)``.

        Args:
            interface_id: The interface.
            page: Limit and cursor.

        Returns:
            Page[IdentityHistoryEntry]: The entries; empty for unknown interfaces.

        Raises:
            ValidationError: If ``page.cursor`` is invalid.
        """
        ...

    def lifecycle_transitions(self, interface_id: InterfaceId) -> tuple[LifecycleTransition, ...]:
        """List an interface's stored lifecycle transitions, oldest first (LIFE-006).

        Args:
            interface_id: The interface.

        Returns:
            tuple[LifecycleTransition, ...]: At most ``MAX_TRANSITIONS``; empty for
            unknown interfaces.

        Raises:
            None
        """
        ...

    def last_changes(self, limit: int) -> dict[DeviceId, datetime]:
        """Return each device's newest lifecycle transition time, in one read (TUI-002).

        Args:
            limit: Most devices to return; the device list reads at most this many.

        Returns:
            dict[DeviceId, datetime]: Devices with at least one stored transition.

        Raises:
            None
        """
        ...


class AuditRepository(Protocol):
    """Append-only audit events (SEC-018), listed newest first ``(occurred_at, id)``."""

    def append(self, event: AuditEvent) -> None:
        """Record an event in the current unit of work.

        Args:
            event: The redacted event.

        Returns:
            None

        Raises:
            DuplicateError: If the event ID is already used.
        """
        ...

    def list_page(self, page: PageRequest, where: AuditFilter | None = None) -> Page[AuditEvent]:
        """List events, newest first.

        Args:
            page: Limit and cursor.
            where: Filter, or ``None`` for all events.

        Returns:
            Page[AuditEvent]: The events and the total match count.

        Raises:
            ValidationError: If ``page.cursor`` is invalid.
        """
        ...
