"""Bodies and answers of the region endpoints (META-014, E.41).

``RegionOut`` is one region, in the list and in every other answer.
``RegionRecordOut`` adds what a write did, as for a site. ``path`` tells two
regions of one name apart, and ``parent`` links to the region around it.
``sites`` and ``regions`` count what is in use directly inside: a region is
retired only when both are 0.

Bodies use the keys of a ``[[regions]]`` table, so the file and the API
describe a region the same way; ``retired`` is the one key the file does not
have. In a ``PATCH`` an absent field keeps its value and ``null`` clears it
(``retired`` to false). Unknown fields are refused. A body names the parent in
text (E.41); an answer gives its ID, name and path.

Dependencies:
    pydantic: Body and answer models.
    vakr.api.schemas_inventory: Field bounds and warnings.
    vakr.inventory.edits: The record.
    vakr.domain.region_tree: How an answer names a region.

Safety:
    A region holds no secret.

Example:
    >>> RegionPatch(version=2, parent=None).model_fields_set == {"version", "parent"}
    True
"""

from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from vakr.api.paging import PageInfo
from vakr.api.schemas_inventory import Comment, FieldNote, Name, Reference, notes, text_of
from vakr.domain.enums import ManagedByKind
from vakr.domain.region_tree import RegionRef
from vakr.domain.regions import MAX_REGION_CODE
from vakr.inventory.decided import open_to_an_admin
from vakr.inventory.edits.region_writes import RegionRecord
from vakr.query import to_jsonable

_STRICT = ConfigDict(extra="forbid")


class _RegionFields(BaseModel):
    """The optional ``[[regions]]`` keys."""

    model_config = _STRICT
    code: Annotated[str, Field(min_length=1, max_length=MAX_REGION_CODE)] | None = None
    parent: Reference | None = Field(
        default=None, description="The region it is inside: a name, code, path, or UUID."
    )
    description: Comment | None = None


class RegionCreate(_RegionFields):
    """Body of ``POST /api/v1/regions``."""

    name: Name


class RegionPatch(_RegionFields):
    """Body of ``PATCH /api/v1/regions/{uuid}``: ``version`` plus what changes."""

    version: int = Field(ge=1, description="The version this change is based on (DB-003).")
    name: Name | None = None
    retired: bool | None = Field(
        default=None, description="true removes the region; false restores."
    )


class RegionOut(BaseModel):
    """A region (META-014)."""

    id: UUID
    name: str = Field(description="Unique in its parent only.")
    code: str | None
    path: str = Field(description="The names from the top region down: Americas > Central.")
    parent: RegionRef | None = Field(description="The region it is directly inside.")
    description: str
    retired: bool
    sites: int = Field(description="Sites in use directly in it.")
    regions: int = Field(description="Regions in use directly in it.")
    managed_by: ManagedByKind
    managed_by_source: str = Field(description="The managing file, or `api`.")
    hid: UUID | None = Field(description="Its key in hirdir (META-016).")
    editable: bool = Field(description="False when a file manages it (META-008).")
    closed_fields: list[str] = Field(description="Fields that hirdir decides (META-020).")
    version: int


class RegionPage(BaseModel):
    """A page of regions, in name order, retired ones included."""

    items: list[RegionOut]
    page: PageInfo


class RegionRecordOut(RegionOut):
    """A region's editable record, as the record endpoint and every write answer it."""

    changes: list[str] = Field(description="What this write changed; empty for a read.")
    warnings: list[FieldNote]


def region_out(record: RegionRecord) -> dict[str, Any]:
    """Return a region as the ``RegionOut`` JSON object.

    Args:
        record: The record.

    Returns:
        dict[str, Any]: The answer.

    Raises:
        None
    """
    r, owner = record.region, record.region.managed_by
    editable, shut = open_to_an_admin("region", owner)
    return {
        "id": str(r.id), "name": r.name, "code": r.code, "path": record.path,
        "parent": to_jsonable(record.parent), "description": r.description,
        "retired": r.retired, "sites": record.sites, "regions": record.regions,
        "managed_by": owner.kind.value, "managed_by_source": owner.source,
        "editable": editable, "closed_fields": shut, "hid": text_of(r.hid), "version": r.version,
    }  # fmt: skip


def region_json(record: RegionRecord) -> dict[str, Any]:
    """Return a region record as the ``RegionRecordOut`` JSON object.

    Args:
        record: The record.

    Returns:
        dict[str, Any]: The answer.

    Raises:
        None
    """
    return region_out(record) | {
        "changes": list(record.changes), "warnings": notes(record.warnings)}  # fmt: skip
