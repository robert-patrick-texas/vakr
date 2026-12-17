"""``RegionEditor``: add, change, retire, and restore regions by hand, audited (META-014, E.41).

It follows ``SiteEditor``: the fields are checked as a file's are, a change
carries the version it is based on (DB-003), a region ``inventory.toml``
manages refuses changes by naming the file (META-008), and a change that
changes nothing writes nothing. ``retired`` removes a region and ``false``
restores it (META-009). A region that still holds a site or a region in use
is not retired.

Dependencies:
    vakr.inventory.edits: The shared region writes, ownership, and the audit.
    vakr.ports.metadata: The unit of work.

Safety:
    Audit summaries never echo a description. Synchronous: the API calls it in
    a worker thread.

Example:
    >>> RegionEditor(factory, SystemClock()).create({"name": "EMEA"}, actor="a")  # doctest: +SKIP
"""

from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from vakr.domain.errors import NotFoundError
from vakr.domain.ids import RegionId, new_id
from vakr.domain.ownership import API_MANAGED
from vakr.domain.regions import Region, join_path
from vakr.inventory.edits.fields import only_keys, over
from vakr.inventory.edits.file_texts import file_advice, stored_snapshot
from vakr.inventory.edits.ownership import require_api_owner
from vakr.inventory.edits.records import audit
from vakr.inventory.edits.region_fields import REGION_KEYS, parse_region_edit, region_table
from vakr.inventory.edits.region_writes import (
    RegionRecord,
    changed_region,
    region_details,
    region_record,
    require_place,
    store_region,
    stored_tree,
)
from vakr.inventory.places import RegionNames
from vakr.inventory.plan_model import diff
from vakr.inventory.upstream import Upstream, require_own_add
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWorkFactory

REGION_EDIT_KEYS = (*REGION_KEYS, "retired")
"""What a region change may set."""


class RegionEditor:
    """Manual region writes and the record read they need."""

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

    def get(self, region_id: RegionId) -> RegionRecord | None:
        """Return a region with the number of sites and regions in it.

        Args:
            region_id: The region.

        Returns:
            RegionRecord | None: The record, or ``None`` when there is no such region.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        with self._metadata() as uow:
            region = uow.regions.get(region_id)
            return region_record(uow, region, stored_tree(uow)) if region else None

    def create(self, fields: Mapping[str, Any], *, actor: str, request_id: str | None = None
               ) -> RegionRecord:  # fmt: skip
        """Store a new API-managed region and its ``region.create`` event.

        Args:
            fields: ``REGION_KEYS``; ``name`` is required.
            actor: Who creates it.
            request_id: The API request, if any.

        Returns:
            RegionRecord: The stored region (version 1).

        Raises:
            AddedElsewhereError: hirdir adds the regions (409 ``refused``).
            InventoryError: A field problem, a taken name, or a place that is not allowed (422).
        """
        require_own_add(self._upstream, "region")
        entry = parse_region_edit(only_keys(fields, REGION_KEYS))
        with self._metadata() as uow:
            base = Region(RegionId(new_id(RegionId)), entry.name, API_MANAGED)
            before = stored_snapshot(uow)
            region = uow.regions.add(changed_region(base, entry, False, before.tree, new=True))
            tree = stored_tree(uow)  # after the write: what is committed now
            require_place(tree, region.id)
            parent = RegionNames(tree).write(region.parent_id)
            changes = ("created", *diff([("code", None, region.code), ("parent", None, parent)]),
                       *(("description changed",) if region.description else ()))  # fmt: skip
            advice = file_advice(uow, before, "name")
            audit(uow, self._clock.now_utc(), actor, "region.create", ("region", region.id),
                  f"{region.name}: {'; '.join(changes)}", request_id)  # fmt: skip
            uow.commit()
        path = join_path(tree.names(region.id))
        return RegionRecord(region, path, tree.ref(region.parent_id), 0, 0, changes, advice)

    def update(self, region_id: RegionId, changes: Mapping[str, Any], *, version: int | None,
               actor: str, request_id: str | None = None) -> RegionRecord:  # fmt: skip
        """Change a region, if it is API-managed and still at ``version`` (DB-003).

        Args:
            region_id: The region.
            changes: ``REGION_EDIT_KEYS`` that change; ``None`` clears a field.
            version: The version the change is based on; ``None`` is the stored one.
            actor: Who changes it.
            request_id: The API request, if any.

        Returns:
            RegionRecord: The region, one version later unless nothing changed.

        Raises:
            NotFoundError: No such region (404).
            FileManagedError: A file manages it (409 ``managed_by_file``).
            ConflictError: Someone changed it since ``version`` (409).
            InventoryError: A field problem, or a place that is not allowed (422).
            RegionInUseError: It would be retired while it holds something in use (409 ``refused``).
        """
        edits = only_keys(changes, REGION_EDIT_KEYS)
        with self._metadata() as uow:
            region = uow.regions.get(region_id)
            if region is None:
                raise NotFoundError("region", region_id)
            before = stored_snapshot(uow)
            names = RegionNames(before.tree)
            retired = bool(edits.pop("retired")) if "retired" in edits else region.retired
            stored = region_table(region, names.write(region.parent_id))
            entry = parse_region_edit(over(stored, edits))
            details = region_details(region, entry, retired, names)
            fields = [d.split(":", 1)[0].removesuffix(" changed") for d in details]
            require_api_owner("region", region, fields, self._upstream)
            if not details:
                return region_record(uow, region, before.tree)
            based = replace(region, version=region.version if version is None else version)
            new = changed_region(based, entry, retired, before.tree, new=False)
            record = store_region(uow, region, new, before, details)
            action = "region.retire" if retired and not region.retired else "region.update"
            audit(uow, self._clock.now_utc(), actor, action, ("region", region.id),
                  f"{region.name}: {'; '.join(details)}", request_id)  # fmt: skip
            uow.commit()
        return record

    def retire(self, region_id: RegionId, *, version: int | None, actor: str,
               request_id: str | None = None) -> RegionRecord:  # fmt: skip
        """Remove a region: the soft delete (META-009); refused while it holds something in use.

        Args:
            region_id: The region.
            version: The version the removal is based on; ``None`` is the stored one.
            actor: Who removes it.
            request_id: The API request, if any.

        Returns:
            RegionRecord: The retired region; unchanged when it was retired already.

        Raises:
            NotFoundError: No such region (404).
            FileManagedError: A file manages it (409 ``managed_by_file``).
            ConflictError: Someone changed it since ``version`` (409).
            RegionInUseError: It still holds a site or a region in use (409 ``refused``).
        """
        return self.update(region_id, {"retired": True}, version=version, actor=actor,
                           request_id=request_id)  # fmt: skip
