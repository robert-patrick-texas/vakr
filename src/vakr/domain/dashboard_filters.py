"""Dashboard widget filters: which interfaces or devices a widget covers (UI-004, DASH-006).

A selection or ranking widget narrows the inventory by site, region (every
region inside it included, META-014), tag, group, carrier, WAN role, or
interest class. Filters refer to inventory by UUID,
never by name, so renaming a site never breaks a dashboard; ``None`` (or
``False``) means "do not filter".

Dependencies:
    dataclasses: Frozen records.
    vakr.domain.checks, enums, errors, ids: Shared invariant checks.

Safety:
    Display text and UUIDs only.

Example:
    >>> InterfaceCriteria(wan_only=True) == InterfaceCriteria()
    False
"""

from dataclasses import dataclass

from vakr.domain.checks import require_bool, require_enum, require_name, require_uuid
from vakr.domain.enums import InterestClass
from vakr.domain.errors import ValidationError
from vakr.domain.ids import GroupId, RegionId, SiteId, TagId

MAX_CARRIER_LENGTH = 255  # as long as an interface's carrier may be (E.26, E.41)
ID_FILTERS = ("site_id", "region_id", "tag_id", "group_id")
"""The filters that name a record by UUID, in both kinds of criteria."""


@dataclass(frozen=True, slots=True)
class InterfaceCriteria:
    """Which interfaces an interface selection or ranking covers; ``None`` does not filter.

    Attributes:
        site_id: Interfaces at this site (an override, else the device's).
        region_id: Interfaces at a site in this region or in a region inside it.
        tag_id: Interfaces with this tag, or on a device with it.
        group_id: Interfaces of devices in this group.
        carrier: Circuits of this carrier (case-insensitive).
        wan_only: Only WAN circuits.
        interest: Only this tier; ``PRIMARY`` finds High priority too (E.42 #5). Never
            ``IGNORED``: vakr doesn't poll those, so they have no graphs (E.45 #18).
    """

    site_id: SiteId | None = None
    region_id: RegionId | None = None
    tag_id: TagId | None = None
    group_id: GroupId | None = None
    carrier: str | None = None
    wan_only: bool = False
    interest: InterestClass | None = None

    def __post_init__(self) -> None:
        """Validate the criteria.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field has the wrong type, the carrier is too long, or
                the tier is Ignored.
        """
        for name in ID_FILTERS:
            require_uuid(getattr(self, name), name, optional=True)
        require_name(self.carrier, "carrier", optional=True)
        if self.carrier is not None and len(self.carrier) > MAX_CARRIER_LENGTH:
            raise ValidationError(
                f"carrier must be at most {MAX_CARRIER_LENGTH} characters", field="carrier"
            )
        require_bool(self.wan_only, "wan_only")
        require_enum(self.interest, InterestClass, "interest", optional=True)
        if self.interest is InterestClass.IGNORED:
            raise ValidationError("a dashboard can't show Ignored interfaces", field="interest")


@dataclass(frozen=True, slots=True)
class DeviceCriteria:
    """Which devices a device selection covers; ``None`` does not filter.

    Attributes:
        site_id: Devices at this site.
        region_id: Devices at a site in this region or in a region inside it.
        tag_id: Devices with this tag.
        group_id: Devices in this group.
    """

    site_id: SiteId | None = None
    region_id: RegionId | None = None
    tag_id: TagId | None = None
    group_id: GroupId | None = None

    def __post_init__(self) -> None:
        """Validate the criteria.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field is not a UUID.
        """
        for name in ID_FILTERS:
            require_uuid(getattr(self, name), name, optional=True)
