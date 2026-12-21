"""Shapes of the bulk add of devices: lines of a name and an address, and shared fields (E.45).

The shared fields use the keys and the bounds of a device body
(``schemas_inventory``), and the import's rules check the rest
(``vakr.inventory.edits.device_batch``). An address may be empty here, so
that the answer names the line that has none. Unknown fields are refused.

Dependencies:
    pydantic: Body and answer models.
    vakr.api.schemas_inventory: The field types and ``FieldNote``.

Safety:
    Answers name a credential reference only, never a secret (SEC-001).

Example:
    >>> DeviceBatchIn(devices=[{"name": "edge9", "address": "192.0.2.9"}]).check_only
    False
"""

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from vakr.api.schemas_inventory import (
    Comment,
    Duration,
    FieldNote,
    Labels,
    Name,
    Reference,
    Settable,
    nfc_at_most,
)
from vakr.domain.enums import ReachabilityStrategy
from vakr.inventory.edits.device_batch import MAX_BATCH_DEVICES, Batch
from vakr.inventory.errors import Issue
from vakr.inventory.parse_fields import MAX_NAME

_STRICT = ConfigDict(extra="forbid")


class BatchLine(BaseModel):
    """One device of the list: its name and its poll address."""

    model_config = _STRICT
    name: Annotated[str, Field(json_schema_extra={"maxLength": MAX_NAME}),
                    nfc_at_most(MAX_NAME)]  # fmt: skip
    address: Annotated[str, Field(max_length=MAX_NAME, description="IP literal or DNS name.")]


class DeviceBatchIn(BaseModel):
    """Body of ``POST /api/v1/devices/batch``: the list and what each device takes."""

    model_config = _STRICT
    check_only: bool = Field(default=False, description="Check the list and add nothing.")
    devices: list[BatchLine] = Field(min_length=1, max_length=MAX_BATCH_DEVICES)
    site: Reference | None = Field(default=None, description="A site's name, code, path, or UUID.")
    credential: Name | None = Field(default=None, description="SNMP credential name, not secret.")
    tags: Labels | None = None
    groups: Labels | None = None
    comment: Comment | None = None
    admin_state: Settable | None = Field(default=None, description="vakr's own state.")
    interval: Duration | None = Field(default=None, description="Poll interval override.")
    reachability: ReachabilityStrategy | None = None


class BatchDeviceOut(BaseModel):
    """One line of the answer."""

    name: str
    address: str
    id: UUID | None = Field(description="The new device; null for a check or a refusal.")


class DeviceBatchOut(BaseModel):
    """What a bulk add would do, or did."""

    added: int = Field(description="Devices added: 0 for a check.")
    devices: list[BatchDeviceOut]
    problems: list[FieldNote] = Field(description="At body.devices[n].<field>, or a shared "
                                      "field such as body.site; any one refuses all.")  # fmt: skip
    warnings: list[FieldNote]


def _notes(issues: tuple[Issue, ...]) -> list[dict[str, str]]:
    """Return issues as ``FieldNote`` objects under ``body``.

    Args:
        issues: Issues by path; an empty path is the whole list.

    Returns:
        list[dict[str, str]]: One object per issue.

    Raises:
        None
    """
    return [{"field": f"body.{i.path}" if i.path else "body", "message": i.reason} for i in issues]


def batch_json(body: DeviceBatchIn, batch: Batch) -> dict[str, object]:
    """Return a batch as the ``DeviceBatchOut`` JSON object.

    Args:
        body: The request.
        batch: What the check or the add found.

    Returns:
        dict[str, object]: The answer.

    Raises:
        None
    """
    ids = [str(i) for i in batch.ids] or [None] * len(body.devices)
    pairs = zip(body.devices, ids, strict=True)
    lines = [{"name": d.name, "address": d.address, "id": i} for d, i in pairs]
    return {"added": len(batch.ids), "devices": lines, "problems": _notes(batch.problems),
            "warnings": _notes(batch.warnings)}  # fmt: skip
