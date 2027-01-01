"""Writes shared by ``inventory apply``, ``inventory import``, ``interface claim``, and edits.

- ``found`` and ``annotate`` serve ``inventory apply`` and ``interface claim``
  (META-008, E.19). ``note_tier_move`` adds the ``interface.ignore`` or
  ``interface.unignore`` event when a write moves Ignored (E.45 #25, E.48 #26).
- ``retired_meanwhile`` and ``retired_region`` keep a device away from a
  retired site, and a site from a retired region (E.37 decision 14, E.41).
  Validation reads them before the first write; one that an admin retires in
  between would still be named. So after its writes, every writer reads each
  place it gave a record again, by UUID, inside the write transaction, which
  sees every committed change.

Dependencies:
    vakr.inventory.catalog, plan_interfaces: Tags and the wanted annotation.

Safety:
    Writes only inside the caller's unit of work, as ``file:inventory.toml``.

Example:
    >>> found(1, "device", None)
    1
"""

from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime
from uuid import UUID

from vakr.domain.errors import NotFoundError
from vakr.domain.ids import InterfaceId, SiteId
from vakr.domain.interfaces import Interface, InterfaceAnnotation
from vakr.domain.inventory import Device, Site
from vakr.domain.source import POLLED
from vakr.inventory.catalog import ensure_tags
from vakr.inventory.collectors import off_everywhere
from vakr.inventory.decided import keep_circuit
from vakr.inventory.errors import InventoryError, Issue
from vakr.inventory.model import (
    FILE_OWNER,
    AnnotationEntry,
)
from vakr.inventory.plan_interfaces import wanted_annotation
from vakr.inventory.reads import expected_collectors
from vakr.inventory.tier_events import note_tier_move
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


def annotate(uow: MetadataUnitOfWork, key: InterfaceId, entry: AnnotationEntry | None,
             now: datetime, actor: str) -> Interface:  # fmt: skip
    """Write the owned fields of a file-governed interface.

    Args:
        uow: The open unit of work.
        key: The interface.
        entry: The annotation, or ``None`` to restore the defaults.
        now: Change time (UTC).
        actor: Who writes, for an ``interface.ignore`` or ``interface.unignore`` event.

    Returns:
        Interface: The stored interface.

    Raises:
        DomainError: From the repository.
    """
    stored = found(uow.interfaces.get(key), "interface", key)
    want = wanted_annotation(entry) if entry else InterfaceAnnotation()
    changed = replace(
        stored, comment=entry.comment if entry else "",
        tags=ensure_tags(uow, entry.tags if entry else (), FILE_OWNER, FROM_FILE),
        annotation=keep_circuit(want, stored.annotation),
        updated_at=max(now, stored.updated_at),
    )  # fmt: skip
    note_tier_move(uow, stored, changed, actor=actor, at=changed.updated_at)
    return uow.interfaces.update(changed, writer=FILE_OWNER)


NOBODY_POLLS = "Off at every collector, so nobody would poll it; turn a collector on for it first"


def retired_meanwhile(uow: MetadataUnitOfWork, site_id: SiteId | None) -> str | None:
    """Say why a device may not stay at a site that was retired after the checks read it.

    The site is read by UUID, so a rename in the same change cannot hide it.

    Args:
        uow: The unit of work, after its first write.
        site_id: The site the device was given, if any.

    Returns:
        str | None: The reason, or ``None`` when the site is not retired.

    Raises:
        None
    """
    site = uow.sites.get(site_id) if site_id is not None else None
    if site is None or not site.retired:
        return None
    return f"site {site.name!r} was retired while this change was made; choose another site"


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


type Written = tuple[Device | None, Device]
"""A device before a write, ``None`` for a new one, and after it."""


def require_polled(uow: MetadataUnitOfWork, written: Sequence[Written]) -> None:
    """Refuse a write that leaves a device to be polled by nobody (MPOS-009, MPOS-012).

    Every way that a person changes a device comes here before it commits: its page, ticked rows,
    the API, an import, and ``inventory.toml``. A collector may have been retired after the checks
    read them, or while the device was retired itself. A device that was so before is not refused:
    another field of it may change.

    Args:
        uow: The unit of work, after its writes.
        written: The devices that it wrote.

    Returns:
        None

    Raises:
        InventoryError: At ``admin_state`` where the write took the device up again, else at
            ``collectors_off``; nothing is committed.
    """
    new = [(was, now) for was, now in written if now.admin_state in POLLED and now.collector_choices
           and (was is None or was.admin_state not in POLLED
                or was.collector_choices != now.collector_choices)]  # fmt: skip
    living = expected_collectors(uow) if new else ()
    problems = [Issue("collectors_off" if was is None or was.admin_state in POLLED
                      else "admin_state", f"{now.name}: {NOBODY_POLLS}")
                for was, now in new if living and off_everywhere(now, living)]  # fmt: skip
    if problems:
        raise InventoryError("device", problems)
