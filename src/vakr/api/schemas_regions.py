"""Bodies and answers of the region write endpoints (META-014, E.41).

Bodies use the keys of a ``[[regions]]`` table, so the file and the API
describe a region the same way; ``retired`` is the one key the file does not
have. In a ``PATCH`` an absent field keeps its value and ``null`` clears it
(``retired`` to false). Unknown fields are refused.

Dependencies:
    pydantic: Body and answer models.
    vakr.api.schemas_inventory: Field bounds and warnings.
    vakr.inventory.edits: The record.

Safety:
    A region holds no secret.

Example:
    >>> RegionPatch(version=2, parent=None).model_fields_set == {"version", "parent"}
    True
"""

from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from vakr.api.schemas_inventory import Comment, FieldNote, Name, notes
from vakr.domain.enums import ManagedByKind
from vakr.domain.references import MAX_REFERENCE
from vakr.domain.regions import MAX_REGION_CODE
from vakr.inventory.edits.region_writes import RegionRecord

_STRICT = ConfigDict(extra="forbid")
Reference = Annotated[str, Field(min_length=1, max_length=MAX_REFERENCE)]
"""Names a region or a site: its name, code, path, or UUID."""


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


class RegionRecordOut(BaseModel):
    """A region's editable record, as every write answers it."""

    id: UUID
    name: str
    code: str | None
    parent_id: UUID | None
    parent: str | None = Field(description="The text that names the region it is inside.")
    description: str
    retired: bool
    sites: int = Field(description="Sites in use directly in it.")
    regions: int = Field(description="Regions in use directly in it.")
    managed_by: ManagedByKind
    managed_by_source: str = Field(description="The managing file, or `api`.")
    editable: bool = Field(description="False when a file manages it (META-008).")
    version: int
    changes: list[str] = Field(description="What this write changed.")
    warnings: list[FieldNote]


def region_json(record: RegionRecord) -> dict[str, Any]:
    """Return a region record as the ``RegionRecordOut`` JSON object.

    Args:
        record: The record.

    Returns:
        dict[str, Any]: The answer.

    Raises:
        None
    """
    r, owner = record.region, record.region.managed_by
    return {
        "id": str(r.id), "name": r.name, "code": r.code,
        "parent_id": str(r.parent_id) if r.parent_id else None, "parent": record.parent,
        "description": r.description, "retired": r.retired, "sites": record.sites,
        "regions": record.regions, "managed_by": owner.kind.value,
        "managed_by_source": owner.source, "editable": owner.kind is ManagedByKind.API,
        "version": r.version, "changes": list(record.changes), "warnings": notes(record.warnings),
    }  # fmt: skip
