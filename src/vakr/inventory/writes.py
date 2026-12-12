"""Writes shared by ``inventory apply``, ``inventory import``, ``interface claim``, and edits.

- ``found`` and ``annotate`` serve ``inventory apply`` and ``interface claim``
  (META-008, E.19).
- ``retired_meanwhile`` and ``require_open_sites`` keep a device away from a
  retired site (E.37 decision 14). Validation reads sites before the first
  write; a site an admin retires in between would still be named. So after
  its writes, every writer reads each site it gave a device again, by UUID,
  inside the write transaction, which sees every committed change.

Dependencies:
    vakr.inventory.catalog, plan_interfaces: Tags and the wanted annotation.

Safety:
    Writes only inside the caller's unit of work, as ``file:inventory.toml``.

Example:
    >>> found(1, "device", None)
    1
"""

from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime
from uuid import UUID

from vakr.domain.errors import NotFoundError
from vakr.domain.ids import InterfaceId, SiteId
from vakr.domain.interfaces import Interface, InterfaceAnnotation
from vakr.domain.inventory import Site
from vakr.inventory.catalog import ensure_tags
from vakr.inventory.errors import InventoryError, Issue
from vakr.inventory.model import FILE_OWNER, AnnotationEntry, DeviceEntry, SiteEntry
from vakr.inventory.plan_interfaces import wanted_annotation
from vakr.inventory.plan_model import InventoryPlan
from vakr.ports.metadata import MetadataUnitOfWork

FROM_FILE = "Created from inventory.toml."
"""Description of tags and groups the file creates."""


def found[T](record: T | None, kind: str, key: UUID | None) -> T:
    """Return a record read for a planned change, which must still exist.

    Args:
        record: The record, or ``None``.
        kind: Entity kind, for the error.
        key: Its UUID, if known.

    Returns:
        T: The record.

    Raises:
        NotFoundError: If it vanished, which nothing in vakr does (META-009).
    """
    if record is None:
        raise NotFoundError(kind, key)
    return record


def annotate(
    uow: MetadataUnitOfWork, key: InterfaceId, entry: AnnotationEntry | None, now: datetime
) -> Interface:
    """Write the owned fields of a file-governed interface.

    Args:
        uow: The open unit of work.
        key: The interface.
        entry: The annotation, or ``None`` to restore the defaults.
        now: Change time (UTC).

    Returns:
        Interface: The stored interface.

    Raises:
        DomainError: From the repository.
    """
    stored = found(uow.interfaces.get(key), "interface", key)
    changed = replace(
        stored, comment=entry.comment if entry else "",
        tags=ensure_tags(uow, entry.tags if entry else (), FILE_OWNER, FROM_FILE),
        annotation=wanted_annotation(entry) if entry else InterfaceAnnotation(),
        updated_at=max(now, stored.updated_at),
    )  # fmt: skip
    return uow.interfaces.update(changed, writer=FILE_OWNER)


def retired_meanwhile(uow: MetadataUnitOfWork, site_id: SiteId | None, name: str | None
                      ) -> str | None:  # fmt: skip
    """Say why a device may not stay at a site that was retired after the checks read it.

    The site is read by UUID, so a rename in the same change cannot hide it.

    Args:
        uow: The unit of work, after its first write.
        site_id: The site the device was given, if any.
        name: The site's name as the change gave it.

    Returns:
        str | None: The reason, or ``None`` when the site is not retired.

    Raises:
        None
    """
    site = uow.sites.get(site_id) if site_id is not None else None
    if site is None or not site.retired:
        return None
    return f"site {name!r} was retired while this change was made; choose another site"


def retired_region(uow: MetadataUnitOfWork, site: Site | None) -> str | None:
    """Say why a site may not be in use where it is: its region is retired (E.41 #7, #8).

    The region is read by UUID after the write, so it shows a retirement that
    another writer committed after the checks.

    Args:
        uow: The unit of work, after its first write.
        site: The site as stored, if any.

    Returns:
        str | None: The reason, or ``None`` when the site may stay.

    Raises:
        None
    """
    if site is None or site.retired or site.region_id is None:
        return None
    region = uow.regions.get(site.region_id)
    if region is None or not region.retired:
        return None
    return f"region {region.name!r} is retired: restore it first, or choose another region"


def require_open_sites(uow: MetadataUnitOfWork, plan: InventoryPlan, sites: Mapping[str, SiteId]
                       ) -> None:  # fmt: skip
    """Refuse a plan that left a device or a site in a place retired meanwhile (E.37 #14, E.41 #7).

    Args:
        uow: The unit of work, after the plan's writes and before its commit.
        plan: The plan just written.
        sites: Site UUID by name, as the writes used them.

    Returns:
        None

    Raises:
        InventoryError: At ``devices[n].site`` or ``sites[n].region`` for each; nothing is
            committed.
    """
    problems = [Issue(f"{e.at}.site", why) for c in plan.changes
                if isinstance(e := c.entry, DeviceEntry) and e.site
                and (why := retired_meanwhile(uow, sites.get(e.site), e.site))]  # fmt: skip
    problems += [Issue(f"{e.at}.region", why) for c in plan.changes
                 if isinstance(e := c.entry, SiteEntry) and e.region
                 and (why := retired_region(uow, uow.sites.get(sites[e.name])))]  # fmt: skip
    if problems:
        raise InventoryError(plan.source, problems)
