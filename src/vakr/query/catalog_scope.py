"""Interface scopes and references shared by lists, rankings, and the overview (UI-008, UI-009).

``InterfaceScope`` is the filter set every M4 interface view accepts: by
device, site (the interface's override, else its device's), region (that of
the site, every region inside it included, META-014), tag (the
interface's operator or description tags, or its device's tags), device
group, carrier (case-insensitive exact name), WAN circuits only, interest
class (the tier that counts; ``primary`` finds High priority too, E.42;
Ignored interfaces only when asked for, so no list, ranking or graph shows them, E.45 #18),
lifecycle, and "not yet classified" (META-013: no interest, sticky, or WAN
annotation, no vakr tag, and no description-keyword tag). Retired
interfaces and interfaces of retired devices are left
out unless asked for (7.5, LIFE-002). ``interface_ref`` names an interface
the way every view shows it.

Dependencies:
    vakr.query.catalog_index, catalog_views, interface_rows: Index, views, names.

Safety:
    Pure; filters compare IDs, enums, and case-folded names only.

Example:
    >>> InterfaceScope().include_retired, InterfaceScope(carrier="ACME").carrier
    (False, 'ACME')
"""

from dataclasses import dataclass
from uuid import UUID

from vakr.domain.enums import AdminState, InterestClass, InterfaceLifecycle
from vakr.domain.ids import DeviceId, GroupId, RegionId, SiteId, TagId
from vakr.domain.interest import interest_listed
from vakr.domain.interfaces import Interface, InterfaceAnnotation
from vakr.domain.inventory import Device
from vakr.logic.natural import natural_key
from vakr.query.catalog_index import CatalogIndex
from vakr.query.catalog_views import InterfaceRef
from vakr.query.interface_rows import display_name, markers_of

type RefKey = tuple[tuple[tuple[str | int, ...], str], tuple[tuple[str | int, ...], str], str]


@dataclass(frozen=True, slots=True)
class InterfaceScope:
    """Which interfaces a view covers; ``None`` fields do not filter.

    Attributes:
        device_id: Only this device's interfaces.
        site_id: Only interfaces at this site.
        region_id: Only interfaces at a site in this region or in a region inside it.
        tag_id: Only interfaces with this tag, or on a device with it.
        group_id: Only interfaces of devices in this group.
        carrier: Only circuits of this carrier (case-insensitive).
        enterprise_circuit_id: Only circuits with this ID, compared whole (case-insensitive).
        wan_only: Only WAN circuits.
        interest: Only this tier; ``PRIMARY`` finds ``HIGH`` too (E.42 #5); ``None``
            every tier but ``IGNORED`` (E.45 #18).
        lifecycle: Only this lifecycle state; overrides ``include_retired``.
        include_retired: Include retired interfaces and retired devices.
        unclassified: Only interfaces not yet classified (META-013).
        circuit_hid: Only the circuit with this key in hirdir (META-016).
        operator: Only interfaces of devices that this operator runs (case-insensitive).
    """

    device_id: DeviceId | None = None
    site_id: SiteId | None = None
    region_id: RegionId | None = None
    tag_id: TagId | None = None
    group_id: GroupId | None = None
    carrier: str | None = None
    wan_only: bool = False
    interest: InterestClass | None = None
    lifecycle: InterfaceLifecycle | None = None
    include_retired: bool = False
    unclassified: bool = False
    enterprise_circuit_id: str | None = None
    circuit_hid: UUID | None = None
    operator: str | None = None

    def select(self, index: CatalogIndex) -> list[Interface]:
        """List the interfaces in scope.

        Args:
            index: The inventory.

        Returns:
            list[Interface]: Those that match every set filter, in index order.

        Raises:
            None
        """
        sites, pool = index.sites_at(self.site_id, self.region_id), index.interfaces
        if self.device_id is not None:  # few are left, so the other rules cost little
            pool = [i for i in pool if i.device_id == self.device_id]
        return [i for i in pool if self._matches(index, i, sites)]

    def _inventory_ok(
        self, index: CatalogIndex, iface: Interface, sites: frozenset[SiteId] | None
    ) -> bool:
        """Apply the site, region, tag, and group filters, and leave out a device that is gone.

        Args:
            index: The inventory.
            iface: The interface.
            sites: The sites in scope, or ``None`` for any site and none.

        Returns:
            bool: True when every set filter matches.

        Raises:
            None
        """
        device = index.devices.get(iface.device_id)
        if device is None:
            return False
        if not self.include_retired and device.admin_state is AdminState.RETIRED:
            return False
        if not operated_by(device, self.operator):
            return False
        if sites is not None:
            site = index.site_of(iface)
            if site is None or site.id not in sites:
                return False
        tags = iface.tags | iface.description_tags | device.tags
        if self.tag_id is not None and self.tag_id not in tags:
            return False
        return self.group_id is None or self.group_id in device.groups

    def _matches(
        self, index: CatalogIndex, iface: Interface, sites: frozenset[SiteId] | None
    ) -> bool:
        """Tell whether an interface is in scope.

        Args:
            index: The inventory.
            iface: The interface.
            sites: The sites in scope, or ``None`` for any site and none.

        Returns:
            bool: True when every set filter matches.

        Raises:
            None
        """
        if self.lifecycle is not None:
            if iface.lifecycle is not self.lifecycle:
                return False
        elif not self.include_retired and iface.lifecycle is InterfaceLifecycle.RETIRED:
            return False
        if not interest_listed(self.interest, iface.interest):
            return False
        return self._annotation_ok(iface) and self._inventory_ok(index, iface, sites)

    def _annotation_ok(self, iface: Interface) -> bool:
        """Apply the WAN, circuit, and "not yet classified" filters.

        Args:
            iface: The interface.

        Returns:
            bool: True when every set filter matches.

        Raises:
            None
        """
        a = iface.annotation
        if (self.wan_only and not iface.on_wan_page) or (self.unclassified and classified(iface)):
            return False
        return self.circuit_ok(a)

    def circuit_ok(self, a: InterfaceAnnotation) -> bool:
        """Apply the filters by carrier, enterprise circuit ID, and key in hirdir.

        Args:
            a: An interface's annotation.

        Returns:
            bool: True when each one that is set matches, without regard to case.

        Raises:
            None
        """
        if self.circuit_hid is not None and a.circuit_hid != self.circuit_hid:
            return False
        pairs = ((self.carrier, a.carrier), (self.enterprise_circuit_id, a.enterprise_circuit_id))
        return all(not want or (have or "").casefold() == want.casefold() for want, have in pairs)


def retired(index: CatalogIndex, iface: Interface) -> bool:
    """Tell whether an interface, or its device, is retired.

    Args:
        index: The inventory.
        iface: The interface.

    Returns:
        bool: True when either is retired, or the device is unknown.

    Raises:
        None
    """
    device = index.devices.get(iface.device_id)
    return (iface.lifecycle is InterfaceLifecycle.RETIRED or device is None
            or device.admin_state is AdminState.RETIRED)  # fmt: skip


def operated_by(device: Device, operator: str | None) -> bool:
    """Tell whether an operator runs a device (META-016).

    Args:
        device: The device.
        operator: The operator's label, or ``None`` for any and none.

    Returns:
        bool: True when it matches, without regard to case.

    Raises:
        None
    """
    said = device.from_source.operator or ""
    return not operator or said.casefold() == operator.casefold()


def classified(iface: Interface) -> bool:
    """Tell whether an interface is classified in vakr or by its description (META-013).

    Args:
        iface: The interface.

    Returns:
        bool: True with a mark of any tier, Other included (E.42 #6), a sticky or
        WAN annotation, a vakr tag, or a tag from a description keyword (as of the
        latest discovery).

    Raises:
        None
    """
    a = iface.annotation
    flags = (a.interest is not None, a.sticky, a.is_wan_circuit, a.not_wan_circuit)
    return any(flags) or bool(iface.tags) or bool(iface.description_tags)


def interface_ref(index: CatalogIndex, iface: Interface) -> InterfaceRef:
    """Name an interface the way every M4 view shows it.

    Args:
        index: The inventory.
        iface: The interface.

    Returns:
        InterfaceRef: The reference.

    Raises:
        None
    """
    device = index.devices.get(iface.device_id)
    site = index.site_of(iface)
    region = index.region_of(site)
    a = iface.annotation
    return InterfaceRef(
        iface.id, iface.device_id, device.name if device else str(iface.device_id),
        display_name(iface), iface.if_alias, iface.if_descr, site.name if site else None,
        region.path if region else None, a.carrier, a.carrier_circuit_id,
        a.enterprise_circuit_id, markers_of(iface),
        iface.lifecycle.value, a.circuit_hid,
    )  # fmt: skip


def place_key(index: CatalogIndex, iface: Interface) -> RefKey:
    """Return the ``ref_key`` of an interface without building its reference.

    Args:
        index: The inventory.
        iface: The interface.

    Returns:
        RefKey: Smaller sorts first.

    Raises:
        None
    """
    device = index.devices.get(iface.device_id)
    name = device.name if device else str(iface.device_id)
    return natural_key(name), natural_key(display_name(iface)), str(iface.id)


def ref_key(ref: InterfaceRef) -> RefKey:
    """Natural order of interfaces across devices: device name, interface name, UUID.

    Args:
        ref: The reference.

    Returns:
        RefKey: Smaller sorts first.

    Raises:
        None
    """
    return natural_key(ref.device), natural_key(ref.name), str(ref.interface_id)
