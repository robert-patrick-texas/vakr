"""Writes shared by ``inventory apply``, ``inventory import``, ``interface claim``, and edits.

- ``found`` and ``annotate`` serve ``inventory apply`` and ``interface claim``
  (META-008, E.19). ``note_unignore`` adds the ``interface.unignore`` event when a
  write takes Ignore off an interface, so the gaps report sees it (E.45 #25).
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

from dataclasses import replace
from datetime import datetime
from uuid import UUID

from vakr.domain.control import AuditEvent
from vakr.domain.enums import AuditOutcome, InterestClass
from vakr.domain.errors import NotFoundError
from vakr.domain.ids import AuditEventId, InterfaceId, SiteId, new_id
from vakr.domain.interfaces import Interface, InterfaceAnnotation
from vakr.domain.inventory import Site
from vakr.inventory.catalog import ensure_tags
from vakr.inventory.decided import keep_circuit
from vakr.inventory.model import (
    FILE_OWNER,
    AnnotationEntry,
)
from vakr.inventory.plan_interfaces import wanted_annotation
from vakr.inventory.plan_model import diff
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
        actor: Who writes, for the ``interface.unignore`` event.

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
    note_unignore(uow, stored, changed, actor, changed.updated_at)
    return uow.interfaces.update(changed, writer=FILE_OWNER)


def note_unignore(uow: MetadataUnitOfWork, had: Interface, now: Interface, actor: str,
                  at: datetime) -> None:  # fmt: skip
    """Add an ``interface.unignore`` event when a write takes Ignore off an interface (E.45 #25).

    The gaps report judges an interface from its last ``interface.unignore``
    event. The tier change and the annotation edit name their own event so. A
    file apply, a claim and hirdir's apply keep their own event and add this one.

    Args:
        uow: The open unit of work.
        had: The interface before the write.
        now: The interface after it.
        actor: Who writes.
        at: When (UTC).

    Returns:
        None

    Raises:
        DuplicateError: Never in practice; IDs are new.
    """
    was, mark = had.annotation.interest, now.annotation.interest
    if was is not InterestClass.IGNORED or mark is InterestClass.IGNORED:
        return
    line = "; ".join(diff([("interest", was, mark)]))
    uow.audit.append(AuditEvent(new_id(AuditEventId), at, actor, "interface.unignore", "interface",
                                now.id, AuditOutcome.SUCCESS,
                                f"{now.if_name or now.if_descr}: {line}"))  # fmt: skip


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
