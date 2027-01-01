"""Shapes of the site endpoints and of bulk device changes (META-006, META-009, E.37).

- ``SiteOut`` and ``SitePage``: the site list. ``retired`` tells a form to
  leave a removed site out of its choices.
- ``SiteCreate``, ``SitePatch``, ``SiteRecordOut``: add, change, and read
  one site. Bodies use the keys of a ``[[sites]]`` table, so the file and
  the API describe a site the same way; ``retired`` is the one key the
  file does not have. A body names the region in text, as the file does
  (E.41); an answer gives its ID, name and path. In a ``PATCH`` an absent
  field keeps its value and ``null`` clears it (``retired`` to false).
  Unknown fields are refused.
- ``DeviceMove``, ``DeviceSelection``, ``BulkOut``: give many devices one
  site, or retire many, all or nothing.

Dependencies:
    pydantic: Body and answer models.
    vakr.api.schemas_inventory: Field bounds and warnings.
    vakr.inventory.edits: The records and the bulk bound.

Safety:
    A site holds no secret. Answers never hold a device's credential.

Example:
    >>> SitePatch(version=2, retired=False).name is None
    True
"""

from dataclasses import dataclass
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from vakr.api.paging import PageInfo
from vakr.api.schemas_inventory import (
    Comment,
    FieldNote,
    Name,
    Reference,
    Settable,
    notes,
    text_of,
)
from vakr.domain.collector_choice import CollectorMode
from vakr.domain.enums import ManagedByKind
from vakr.domain.inventory import Site
from vakr.domain.region_tree import RegionRef
from vakr.inventory.decided import open_to_an_admin
from vakr.inventory.edits.device_bulk import MAX_BULK_DEVICES, BulkOutcome
from vakr.inventory.edits.site_writes import SiteRecord
from vakr.query import to_jsonable

_STRICT = ConfigDict(extra="forbid")
DeviceIds = Annotated[list[UUID], Field(min_length=1, max_length=MAX_BULK_DEVICES,
                                        description="Device UUIDs.")]  # fmt: skip


@dataclass(frozen=True, slots=True)
class SiteOut:
    """A site in the list (META-006).

    Attributes:
        id: Site UUID.
        name: Display name.
        code: Short code; ``None`` for a site that still needs one (META-015).
        region: The region it is directly in, if any: link by ``id``, group and
            show by ``path`` (META-014).
        time_zone: IANA zone, information only; times are shown in the master time zone.
        description: Free text.
        retired: Removed by an admin; no device may name it (E.37).
        hid: The site's key in hirdir, if any (META-016).
    """

    id: UUID
    name: str
    code: str | None
    region: RegionRef | None
    time_zone: str | None
    description: str
    retired: bool
    hid: UUID | None

    @classmethod
    def of(cls, s: Site, region: RegionRef | None) -> SiteOut:
        """Build the list's row of a site: one shape for the API and ``vakr site list``.

        Args:
            s: The site.
            region: The region it is directly in, if any.

        Returns:
            SiteOut: The row.

        Raises:
            None
        """
        return cls(s.id, s.name, s.code, region, s.time_zone, s.description, s.retired, s.hid)


@dataclass(frozen=True, slots=True)
class SitePage:
    """A page of sites.

    Attributes:
        items: The sites, in name order, retired ones included.
        page: Paging facts.
    """

    items: tuple[SiteOut, ...]
    page: PageInfo


class _SiteFields(BaseModel):
    """The optional ``[[sites]]`` keys."""

    model_config = _STRICT
    code: Name | None = Field(default=None, description="Short code. Unique; capitals don't count.")
    region: Reference | None = Field(
        default=None, description="A region's name, code, path, or UUID."
    )
    time_zone: Name | None = Field(default=None, description="IANA zone, such as America/Chicago.")
    description: Comment | None = None


class SiteCreate(_SiteFields):
    """Body of ``POST /api/v1/sites``."""

    name: Name


class SitePatch(_SiteFields):
    """Body of ``PATCH /api/v1/sites/{uuid}``: ``version`` plus what changes."""

    version: int = Field(ge=1, description="The version this change is based on (DB-003).")
    name: Name | None = None
    retired: bool | None = Field(default=None, description="true removes the site; false restores.")


class SiteRecordOut(BaseModel):
    """A site's editable record, as the record endpoint and every write answer it."""

    id: UUID
    name: str
    code: str | None
    region: RegionRef | None = Field(description="The region it is directly in (META-014).")
    time_zone: str | None
    description: str
    retired: bool
    devices: int = Field(description="Devices that name this site, retired ones included.")
    managed_by: ManagedByKind
    managed_by_source: str = Field(description="The managing file, or `api`.")
    hid: UUID | None = Field(description="Its key in hirdir (META-016).")
    editable: bool = Field(description="False when a file manages it (META-008).")
    closed_fields: list[str] = Field(description="Fields that hirdir decides (META-020).")
    version: int
    changes: list[str] = Field(description="What this write changed; empty for a read.")
    warnings: list[FieldNote]


class DeviceMove(BaseModel):
    """Body of ``POST /api/v1/devices/move``: give every device one site, or none."""

    model_config = _STRICT
    devices: DeviceIds
    site: Reference | None = Field(description="A site's name, code, path, or UUID; null: no site.")


class DeviceStates(BaseModel):
    """Body of ``POST /api/v1/devices/state``: give every device vakr's own state (E.44)."""

    model_config = _STRICT
    devices: DeviceIds
    admin_state: Settable = Field(description="enabled (Active), maintenance, ping (ICMP "
                                  "only), or disabled. Retire with /devices/retire.")  # fmt: skip


class DeviceCollectors(BaseModel):
    """Body of ``POST /api/v1/devices/collector``: how one collector polls devices (MPOS-009)."""

    model_config = _STRICT
    devices: DeviceIds
    collector: Reference = Field(description="A collector's name, position, or UUID. The choice "
                                 "for every other collector stays.")  # fmt: skip
    mode: CollectorMode = Field(description="on (ping and SNMP), ping (ping only), or off: "
                                "nothing is sent. Off at every collector is refused.")  # fmt: skip


class DeviceSelection(BaseModel):
    """Body of ``POST /api/v1/devices/retire`` and ``/devices/rediscovery`` (E.48)."""

    model_config = _STRICT
    devices: DeviceIds


class BulkOut(BaseModel):
    """What a bulk device change did."""

    changed: list[UUID]
    unchanged: list[UUID]


def site_json(record: SiteRecord) -> dict[str, Any]:
    """Return a site record as the ``SiteRecordOut`` JSON object.

    Args:
        record: The record.

    Returns:
        dict[str, Any]: The answer.

    Raises:
        None
    """
    s, owner = record.site, record.site.managed_by
    editable, shut = open_to_an_admin("site", owner)
    return {
        "id": str(s.id), "name": s.name, "code": s.code, "region": to_jsonable(record.region),
        "time_zone": s.time_zone, "description": s.description, "retired": s.retired,
        "devices": record.devices, "managed_by": owner.kind.value,
        "managed_by_source": owner.source, "editable": editable, "closed_fields": shut,
        "hid": text_of(s.hid),
        "version": s.version, "changes": list(record.changes), "warnings": notes(record.warnings),
    }  # fmt: skip


def bulk_json(outcome: BulkOutcome) -> dict[str, list[str]]:
    """Return a bulk outcome as the ``BulkOut`` JSON object.

    Args:
        outcome: What the change did.

    Returns:
        dict[str, list[str]]: ``changed`` and ``unchanged`` device UUIDs.

    Raises:
        None
    """
    return {"changed": [str(i) for i in outcome.changed],
            "unchanged": [str(i) for i in outcome.unchanged]}  # fmt: skip
