"""``SiteEditor``: add, change, retire, and restore sites by hand, audited (META-006, E.37).

- ``create`` stores a new API-managed site after the ``[[sites]]`` field
  rules (``site_fields.parse_site``); a name belongs to one site of a region, retired
  or not.
- ``update`` merges a change over the stored site. A change based on an
  older ``version`` is a conflict (DB-003); a change to a site
  ``inventory.toml`` manages is refused naming the file (META-008); a
  change that changes nothing writes nothing. ``retired`` is the one field
  the file does not have: ``true`` removes the site, ``false`` restores it.
- ``retire`` is the soft delete (META-009). It is refused while any device,
  retired ones included, names the site (the owner's decision of
  2026-11-26): move them first (``site_writes``).

A site has no poll settings, but a rename or a removal changes what
policies and dashboards select, so each write moves the change counter
like any inventory write (6.2).

Dependencies:
    vakr.inventory.edits: Fields, ownership, records, and the shared site writes.
    vakr.ports.metadata: The unit of work.

Safety:
    Audit summaries never echo a description. Synchronous: the API calls it
    in a worker thread.

Example:
    >>> SiteEditor(factory, SystemClock()).create({"name": "dal1"}, actor="alice")  # doctest: +SKIP
"""

from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from vakr.domain.errors import NotFoundError
from vakr.domain.ids import SiteId, new_id
from vakr.domain.inventory import Site
from vakr.domain.ownership import API_MANAGED
from vakr.inventory.edits.device_writes import Author
from vakr.inventory.edits.fields import only_keys, over
from vakr.inventory.edits.file_texts import stored_snapshot
from vakr.inventory.edits.ownership import require_api_owner
from vakr.inventory.edits.records import audit
from vakr.inventory.edits.site_checks import (
    region_of,
    require_free_keys,
    require_open_region,
    site_advice,
)
from vakr.inventory.edits.site_fields import SITE_KEYS, parse_site, site_table
from vakr.inventory.edits.site_writes import (
    SITE_EDIT_KEYS,
    SiteRecord,
    device_count,
    site_details,
    store_site,
)
from vakr.inventory.places import load_region_names
from vakr.inventory.plan_model import diff
from vakr.inventory.upstream import Upstream, require_own_add
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWorkFactory


class SiteEditor:
    """Manual site writes and the record reads they need."""

    def __init__(self, metadata: MetadataUnitOfWorkFactory, clock: Clock,
                 upstream: Upstream | None = None) -> None:  # fmt: skip
        """Bind the editor.

        Args:
            metadata: Opens metadata units of work.
            clock: Time source for the audit events.
            upstream: The inventory source, if there is one (E.43).

        Returns:
            None

        Raises:
            None
        """
        self._metadata = metadata
        self._clock = clock
        self._upstream = upstream

    def get(self, site_id: SiteId) -> SiteRecord | None:
        """Return a site with the number of devices that name it.

        Args:
            site_id: The site.

        Returns:
            SiteRecord | None: The record, or ``None`` when there is no such site.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        with self._metadata() as uow:
            site = uow.sites.get(site_id)
            if site is None:
                return None
            region = load_region_names(uow).ref(site.region_id)
            return SiteRecord(site, device_count(uow, site.id), region)

    def create(self, fields: Mapping[str, Any], *, actor: str, request_id: str | None = None
               ) -> SiteRecord:  # fmt: skip
        """Store a new API-managed site and its ``site.create`` event.

        Args:
            fields: ``[[sites]]`` keys; ``name`` is required.
            actor: Who creates it.
            request_id: The API request, if any.

        Returns:
            SiteRecord: The stored site (version 1).

        Raises:
            AddedElsewhereError: hirdir adds the sites (409 ``refused``).
            InventoryError: A field problem, a taken name or code, or no such region (422).
        """
        require_own_add(self._upstream, "site")
        entry = parse_site(only_keys(fields, SITE_KEYS))
        with self._metadata() as uow:
            regions = load_region_names(uow)
            region_id = region_of(regions, entry, None)
            require_free_keys(uow, entry, region_id, None)
            region = regions.write(region_id)
            before = stored_snapshot(uow)
            site = uow.sites.add(Site(SiteId(new_id(SiteId)), entry.name, entry.code, API_MANAGED,
                                      region_id, entry.time_zone, entry.description))  # fmt: skip
            require_open_region(uow, site)
            changes = ("created", *diff([("code", None, entry.code), ("region", None, region),
                                         ("time_zone", None, entry.time_zone)]),
                       *(("description changed",) if entry.description else ()))  # fmt: skip
            advice = site_advice(uow, before, None, site)
            audit(uow, self._clock.now_utc(), actor, "site.create", ("site", site.id),
                  f"{site.name}: {'; '.join(changes)}", request_id)  # fmt: skip
            uow.commit()
        return SiteRecord(site, 0, regions.ref(region_id), changes, advice)

    def update(self, site_id: SiteId, changes: Mapping[str, Any], *, version: int | None,
               actor: str, request_id: str | None = None) -> SiteRecord:  # fmt: skip
        """Change a site, if it is API-managed and still at ``version`` (DB-003).

        Args:
            site_id: The site.
            changes: ``SITE_EDIT_KEYS`` that change; ``None`` clears a field (``retired``: false).
            version: The version the change is based on; ``None`` is the stored one.
            actor: Who changes it.
            request_id: The API request, if any.

        Returns:
            SiteRecord: The site, one version later unless nothing changed.

        Raises:
            NotFoundError: No such site (404).
            FileManagedError: A file manages it (409 ``managed_by_file``).
            ConflictError: Someone changed it since ``version`` (409).
            InventoryError: A field problem or a taken name (422).
            SiteInUseError: It would be retired while devices name it (409 ``refused``).
        """
        edits = only_keys(changes, SITE_EDIT_KEYS)
        author = Author(actor, request_id, self._clock.now_utc())
        with self._metadata() as uow:
            site = uow.sites.get(site_id)
            if site is None:
                raise NotFoundError("site", site_id)
            retired = bool(edits.pop("retired")) if "retired" in edits else site.retired
            regions = load_region_names(uow)
            region = regions.write(site.region_id)
            entry = parse_site(over(site_table(site, region), edits))
            details = site_details(site, entry, retired, regions)
            fields = [d.split(":", 1)[0].removesuffix(" changed") for d in details]
            require_api_owner("site", site, fields, self._upstream)
            if not details:
                return SiteRecord(site, device_count(uow, site.id), regions.ref(site.region_id))
            based = replace(site, version=site.version if version is None else version)
            record = store_site(uow, based, entry, retired, details, author, regions)
            uow.commit()
        return record

    def retire(self, site_id: SiteId, *, version: int | None, actor: str,
               request_id: str | None = None) -> SiteRecord:  # fmt: skip
        """Remove a site: the soft delete (META-009); refused while devices name it.

        Args:
            site_id: The site.
            version: The version the removal is based on; ``None`` is the stored one.
            actor: Who removes it.
            request_id: The API request, if any.

        Returns:
            SiteRecord: The retired site; unchanged when it was retired already.

        Raises:
            NotFoundError: No such site (404).
            FileManagedError: A file manages it (409 ``managed_by_file``).
            ConflictError: Someone changed it since ``version`` (409).
            SiteInUseError: Devices still name it (409 ``refused``).
        """
        return self.update(site_id, {"retired": True}, version=version, actor=actor,
                           request_id=request_id)  # fmt: skip
