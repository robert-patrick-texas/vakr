"""Which devices a view is about, and every device judged once (UI-005, UI-009, E.29).

``DeviceScope`` holds the groupings of the device list: site, region, tag,
group, circuit, operator, state, a key in hirdir, and the recognized model.
``Judged`` holds what one read of the stores says of every device, so a view
that filters, counts or groups devices judges each of them once.

Dependencies:
    vakr.query.catalog_scope: The filters shared with the interface list.
    vakr.query.snapshot, views: What was read, and the rows made of it.

Safety:
    Pure records; the services that fill them bound their reads (E.29).

Example:
    >>> DeviceScope().circuits() is None
    True
"""

from dataclasses import dataclass
from uuid import UUID

from vakr.domain.enums import AdminState
from vakr.domain.ids import GroupId, RegionId, SiteId, TagId
from vakr.domain.inventory import Device
from vakr.query.catalog_scope import InterfaceScope, operated_by
from vakr.query.device_rows import Seen
from vakr.query.snapshot import Inventory, TelemetrySnapshot
from vakr.query.views import DeviceListView, DeviceRow


@dataclass(frozen=True, slots=True)
class DeviceScope:
    """Which devices to browse (UI-009); ``None`` fields do not filter.

    Attributes:
        site_id: Only devices at this site.
        region_id: Only devices at a site in this region or in a region inside it.
        tag_id: Only devices with this tag.
        group_id: Only devices in this group.
        carrier: Only devices with an interface of this carrier (case-insensitive).
        enterprise_circuit_id: Only devices with an interface of this circuit, compared
            whole (case-insensitive); with a carrier, the same interface has both.
        admin_state: Only devices in this admin state.
        hid: Only the device with this key in hirdir (META-016).
        operator: Only devices that this operator runs (case-insensitive).
        circuit_hid: Only devices with an interface of this circuit in hirdir.
        model: Only devices whose recognized model is this catalog entry (E.49 #2).
    """

    site_id: SiteId | None = None
    region_id: RegionId | None = None
    tag_id: TagId | None = None
    group_id: GroupId | None = None
    carrier: str | None = None
    admin_state: AdminState | None = None
    enterprise_circuit_id: str | None = None
    hid: UUID | None = None
    operator: str | None = None
    circuit_hid: UUID | None = None
    model: UUID | None = None

    def circuits(self) -> InterfaceScope | None:
        """Return the filter that one of a device's interfaces must pass.

        Args:
            None

        Returns:
            InterfaceScope | None: ``None`` when no circuit filter is set.

        Raises:
            None
        """
        if not (self.carrier or self.enterprise_circuit_id or self.circuit_hid):
            return None
        return InterfaceScope(
            carrier=self.carrier,
            enterprise_circuit_id=self.enterprise_circuit_id,
            circuit_hid=self.circuit_hid,
        )

    def matches(self, device: Device, sites: frozenset[SiteId] | None) -> bool:
        """Tell whether a device is in scope, apart from its circuits.

        Args:
            device: The device.
            sites: The sites in scope (``CatalogIndex.sites_at``), or ``None`` for any and none.

        Returns:
            bool: True when every set filter of the device itself matches.

        Raises:
            None
        """
        return (
            (sites is None or device.site_id in sites)
            and (self.tag_id is None or self.tag_id in device.tags)
            and (self.group_id is None or self.group_id in device.groups)
            and (self.admin_state is None or device.admin_state is self.admin_state)
            and (self.hid is None or device.hid == self.hid)
            and operated_by(device, self.operator)
        )


@dataclass(frozen=True, slots=True)
class Judged:
    """Every device judged once, with what was read to judge them.

    Attributes:
        rows: Device rows in inventory order.
        view: An empty list view carrying counts, health, and truncation.
        inv: The inventory read.
        snap: The telemetry snapshot read.
        seen: What each position made of each device, in position order.
    """

    rows: list[DeviceRow]
    view: DeviceListView
    inv: Inventory
    snap: TelemetrySnapshot
    seen: dict[UUID, list[Seen]]


@dataclass(frozen=True, slots=True)
class Selection:
    """The devices that a scope and a request take.

    Attributes:
        judged: Every device, and what was read.
        rows: The rows that passed the filters, in inventory order.
    """

    judged: Judged
    rows: list[DeviceRow]
