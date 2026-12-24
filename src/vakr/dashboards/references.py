"""Checks that a dashboard's widgets refer to inventory that exists (UI-004, CFG-004).

A dashboard names interfaces, devices, sites, regions, tags, and groups by UUID. A write that
names one that does not exist is refused with the widget and field it came
from, so nobody saves a dashboard that silently shows less than it
was told to. Retired interfaces exist (inventory is never deleted,
META-009) and stay allowed: the view marks them retired, and editing a
dashboard that already holds one must not fail.

Dependencies:
    vakr.domain: Widgets, IDs, and errors.
    vakr.ports.metadata: The unit of work.

Safety:
    Messages name the widget path and the kind of record, never other data.

Example:
    >>> check_references(uow, widgets)  # doctest: +SKIP
"""

from collections.abc import Callable
from uuid import UUID

from vakr.domain.dashboard_sections import Section
from vakr.domain.dashboard_widgets import (
    DeviceCriteria,
    InterfaceCriteria,
    PinnedInterfaces,
    Widget,
)
from vakr.domain.device_terms import TermBy
from vakr.domain.errors import ValidationError
from vakr.domain.ids import DeviceId, GroupId, RegionId, SiteId, TagId
from vakr.ports.metadata import MetadataUnitOfWork


def _criteria(uow: MetadataUnitOfWork, criteria: InterfaceCriteria | DeviceCriteria,
              where: str) -> None:  # fmt: skip
    """Require the site, region, tag, and group a criteria object names to exist.

    Args:
        uow: An open unit of work.
        criteria: The criteria.
        where: Field path for messages, such as ``widgets[1].criteria``.

    Returns:
        None

    Raises:
        ValidationError: If one does not exist.
    """
    region = criteria.region_id
    missing = (
        ("site_id", criteria.site_id is not None and uow.sites.get(criteria.site_id) is None),
        ("region_id", region is not None and uow.regions.get(region) is None),
        ("tag_id", criteria.tag_id is not None and uow.tags.get(criteria.tag_id) is None),
        ("group_id", criteria.group_id is not None and uow.groups.get(criteria.group_id) is None),
    )
    for name, absent in missing:
        if absent:
            kind = name.removesuffix("_id")
            raise ValidationError(f"{where}.{name}: no such {kind}", field=f"{where}.{name}")


def _section(uow: MetadataUnitOfWork, section: Section, where: str) -> None:
    """Require the records that a section's terms and its site name to exist.

    An organization has no record of its own in vakr, and a kind and a pattern may match
    nothing yet, so those three are not checked.

    Args:
        uow: An open unit of work.
        section: The section.
        where: Its path, such as ``widgets[1]``.

    Returns:
        None

    Raises:
        ValidationError: If one does not exist.
    """
    if section.site_id is not None and uow.sites.get(section.site_id) is None:
        raise ValidationError(f"{where}.site_id: no such site", field=f"{where}.site_id")
    found: dict[TermBy, Callable[[UUID], object]] = {
        TermBy.DEVICE: lambda value: uow.devices.get(DeviceId(value)),
        TermBy.SITE: lambda value: uow.sites.get(SiteId(value)),
        TermBy.REGION: lambda value: uow.regions.get(RegionId(value)),
        TermBy.TAG: lambda value: uow.tags.get(TagId(value)),
        TermBy.GROUP: lambda value: uow.groups.get(GroupId(value)),
    }
    for k, term in enumerate(section.devices):
        read = found.get(term.by)
        if read is not None and isinstance(term.value, UUID) and read(term.value) is None:
            path = f"{where}.devices[{k}].id"
            raise ValidationError(f"{path}: no such {term.by.value}", field=path)


def check_references(uow: MetadataUnitOfWork, widgets: tuple[Widget, ...]) -> None:
    """Require every interface, site, region, tag, and group the widgets name to exist.

    Args:
        uow: An open unit of work.
        widgets: The widgets, in order.

    Returns:
        None

    Raises:
        ValidationError: Naming the first missing reference by its path.
    """
    for n, widget in enumerate(widgets):
        where = f"widgets[{n}]"
        if isinstance(widget, (PinnedInterfaces, Section)):
            for k, iface in enumerate(widget.interfaces):
                if uow.interfaces.get(iface) is None:
                    raise ValidationError(f"{where}.interfaces[{k}]: no such interface",
                                          field=f"{where}.interfaces")  # fmt: skip
        if isinstance(widget, Section):
            _section(uow, widget, where)
        elif not isinstance(widget, PinnedInterfaces):
            _criteria(uow, widget.criteria, f"{where}.criteria")
