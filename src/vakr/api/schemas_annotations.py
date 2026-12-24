"""Shapes of the annotation endpoints: owned fields, bulk tags, tiers and numbers (27.4, E.49).

Bodies use the keys of an ``[[interface_annotations]]`` table, as those of
``vakr.api.schemas_inventory`` use the keys of ``[[devices]]``. An absent
field of a ``PATCH`` keeps its value, and ``null`` clears it. While hirdir
decides an interface's circuit, ``closed_fields`` names the fields that a
form must leave alone (META-020).

Dependencies:
    pydantic: Body and answer models.
    vakr.domain: Enums, bounds, and the fields of a circuit.
    vakr.inventory.edits: Records and the bulk bound.

Safety:
    An annotation holds no secret.

Example:
    >>> AnnotationPatch(version=1, sticky=True).model_dump(exclude_unset=True)
    {'version': 1, 'sticky': True}
"""

import json
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from vakr.api.schemas_inventory import Comment, Labels, Name, text_of
from vakr.domain.circuits import MAX_ENTERPRISE_CIRCUIT_ID, MAX_MBPS, MIN_MBPS, mbps_number
from vakr.domain.enums import CircuitType, InterestClass, ManagedByKind
from vakr.domain.interest import MAX_DISPLAY_RANK, MIN_DISPLAY_RANK, effective_interest
from vakr.inventory.decided import closed_circuit
from vakr.inventory.edits.annotation_tiers import MAX_TIER_INTERFACES
from vakr.inventory.edits.bulk import MAX_BULK_INTERFACES
from vakr.inventory.edits.records import AnnotationRecord
from vakr.query.jsonable import iso_utc

_STRICT = ConfigDict(extra="forbid")
EnterpriseCircuitId = Annotated[str, Field(min_length=1, max_length=MAX_ENTERPRISE_CIRCUIT_ID)]
Mbps = Annotated[float, Field(ge=float(MIN_MBPS), le=float(MAX_MBPS), strict=True,
                             description="Mb/s, with at most two decimals.")]  # fmt: skip
Rate = Annotated[int, Field(ge=1, le=2**63 - 1, description="Bits per second.")]


class AnnotationPatch(BaseModel):
    """Body of ``PATCH /api/v1/interfaces/{uuid}/annotation``."""

    model_config = _STRICT
    version: int = Field(ge=1, description="The version this change is based on (DB-003).")
    interest: InterestClass | None = Field(
        default=None,
        description="The mark: high, primary, secondary (Other) or ignored; null removes it. "
        "An interface with a circuit can't be ignored.",
    )
    high_priority: bool | None = Field(
        default=None, description="true marks High priority; false moves High to Primary."
    )
    sticky: bool | None = None
    wan_circuit: bool | None = None
    not_wan_circuit: bool | None = Field(
        default=None, description="true: off the WAN page, whatever a keyword says (E.48)."
    )
    carrier: Name | None = None
    carrier_circuit_id: Name | None = None
    enterprise_circuit_id: EnterpriseCircuitId | None = None
    circuit_type: CircuitType | None = None
    port_mbps: Mbps | None = Field(
        default=None, description="The circuit's port speed. One rate alone needs it."
    )
    down_mbps: Mbps | None = Field(
        default=None, description="Download rate (inbound); null takes the port speed."
    )
    up_mbps: Mbps | None = Field(
        default=None, description="Upload rate (outbound); null takes the port speed."
    )
    capacity_override_bps: Rate | None = None
    comment: Comment | None = None
    tags: Labels | None = Field(default=None, description="vakr tags; replaces the set.")


class AnnotationOut(BaseModel):
    """An interface's owned fields (META-007, META-011, META-013)."""

    id: UUID
    device_id: UUID
    device: str
    if_name: str
    lifecycle: str
    managed_by: ManagedByKind
    managed_by_source: str
    editable: bool
    closed_fields: list[str] = Field(description="Fields that hirdir decides (META-020).")
    interest: InterestClass | None = Field(description="The mark; null: not marked. "
                                           "ignored: vakr polls nothing of it.")  # fmt: skip
    keyword_interest: InterestClass | None = Field(description="What a description keyword gives.")
    rule_interest: InterestClass | None = Field(description="What a policy rule gives (E.52).")
    effective_interest: InterestClass = Field(description="The tier that counts (E.42, E.52).")
    unmarked_interest: InterestClass = Field(
        description="The tier with no mark: a keyword's, then a rule's, else Other (E.52)."
    )
    sticky: bool
    wan_circuit: bool
    not_wan_circuit: bool = Field(description="Marked not a WAN circuit (E.48).")
    on_wan_page: bool = Field(description="The WAN page lists it: a mark, else a keyword.")
    keyword: str | None = Field(None, description="The keyword that gives its tier, if any.")
    circuit_hid: UUID | None = Field(description="The circuit's key in hirdir (META-016).")
    carrier: str | None
    carrier_hid: UUID | None
    carrier_circuit_id: str | None
    enterprise_circuit_id: str | None
    circuit_type: str | None = Field(description="A type of vakr's list, or hirdir's own text.")
    port_mbps: float | None = Field(description="The circuit's port speed, in Mb/s.")
    down_mbps: float | None = Field(
        description="Download rate (inbound), in Mb/s; null takes the port speed."
    )
    up_mbps: float | None = Field(
        description="Upload rate (outbound), in Mb/s; null takes the port speed."
    )
    capacity_override_bps: int | None
    comment: str
    tags: list[str] = Field(description="Tags added in vakr.")
    description_tags: list[str] = Field(description="Tags from description keywords.")
    classified: bool = Field(description="False: not yet classified (META-013).")
    version: int
    updated_at: datetime
    changes: list[str]


class TagChange(BaseModel):
    """Body of ``POST /api/v1/interfaces/tags``: add and remove vakr tags on many interfaces."""

    model_config = _STRICT
    interfaces: list[UUID] = Field(min_length=1, max_length=MAX_BULK_INTERFACES)
    add: Labels = Field(default_factory=list)
    remove: Labels = Field(default_factory=list)


class TierChange(BaseModel):
    """Body of ``POST /api/v1/devices/{uuid}/interfaces/tier``: one tier for many interfaces."""

    model_config = _STRICT
    interfaces: list[UUID] = Field(min_length=1, max_length=MAX_TIER_INTERFACES,
                                   description="Interfaces of this device.")  # fmt: skip
    tier: InterestClass | None = Field(
        description="high, primary, secondary (Other) or ignored. null clears Ignore: the tier "
        "goes back to the description's keyword, then a policy rule, else Other; other marks stay."
    )


Rank = Annotated[int, Field(ge=MIN_DISPLAY_RANK, le=MAX_DISPLAY_RANK, strict=True)]


class OrderChange(BaseModel):
    """Body of ``POST /api/v1/devices/{uuid}/interfaces/order``: numbers for many interfaces."""

    model_config = _STRICT
    interfaces: dict[UUID, Rank | None] = Field(
        min_length=1, max_length=MAX_TIER_INTERFACES,
        description="Interfaces of this device, each with its number: 0 to 1,000,000, a lower "
        "number first inside its tier; null clears it. A refusal names interfaces[n], counting "
        "from 0 in this order.",
    )  # fmt: skip
    seen: dict[UUID, Rank | None] | None = Field(
        default=None, max_length=MAX_TIER_INTERFACES,
        description="The numbers that the page showed, null for none: where a stored number "
        "differs, nothing changes and the answer is 409 conflict (E.56). Name every interface "
        "whose place the change rests on.",
    )  # fmt: skip


def named_twice(raw: bytes) -> UUID | None:
    """Find an interface that an order change's body names twice (E.50).

    JSON keeps the last value of a repeated key, and two spellings of one UUID
    make one key of the model, so the body as sent is read again for them.

    Args:
        raw: The body as sent; the model has taken it, so it is JSON.

    Returns:
        UUID | None: The first interface named twice, or ``None``.

    Raises:
        None
    """
    found: list[UUID] = []

    def pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
        """Note each UUID that one JSON object holds twice.

        Args:
            items: The object's keys and values, in order.

        Returns:
            dict[str, Any]: The object, as ``json`` would build it.

        Raises:
            None
        """
        seen: set[UUID | str] = set()
        for key, _ in items:
            try:
                same: UUID | str = UUID(key)
            except ValueError:
                same = key  # the top level's keys, which the model has checked
            if same in seen and isinstance(same, UUID):
                found.append(same)
            seen.add(same)
        return dict(items)

    json.loads(raw, object_pairs_hook=pairs)
    return found[0] if found else None


class TagChangeOut(BaseModel):
    """What a tag change did."""

    changed: list[UUID]
    unchanged: list[UUID]


def annotation_json(record: AnnotationRecord) -> dict[str, Any]:
    """Return an annotation record as the ``AnnotationOut`` JSON object.

    Args:
        record: The record.

    Returns:
        dict[str, Any]: Times in UTC ``Z`` (TIME-004).

    Raises:
        None
    """
    i, owner = record.interface, record.interface.managed_by
    a = i.annotation
    shut = sorted(closed_circuit(a))
    classified = (a.interest is not None or a.sticky or a.is_wan_circuit or a.not_wan_circuit
                  or bool(record.tags) or bool(record.description_tags))  # fmt: skip
    unmarked = effective_interest(None, i.from_description.interest, i.rule_interest,
                                  circuit=a.carries_circuit)  # fmt: skip
    return {
        "id": str(i.id), "device_id": str(i.device_id), "device": record.device,
        "if_name": i.if_name or i.if_descr, "lifecycle": i.lifecycle.value,
        "managed_by": owner.kind.value, "managed_by_source": owner.source,
        "editable": owner.kind is ManagedByKind.API, "closed_fields": shut, "interest": a.interest,
        "keyword_interest": i.from_description.interest, "rule_interest": i.rule_interest,
        "effective_interest": i.interest, "unmarked_interest": unmarked,
        "sticky": a.sticky, "wan_circuit": a.is_wan_circuit, "circuit_hid": text_of(a.circuit_hid),
        "not_wan_circuit": a.not_wan_circuit, "on_wan_page": i.on_wan_page,
        "carrier": a.carrier, "carrier_hid": text_of(a.carrier_hid),
        "carrier_circuit_id": a.carrier_circuit_id,
        "enterprise_circuit_id": a.enterprise_circuit_id, "circuit_type": a.circuit_type,
        "port_mbps": mbps_number(a.port_bps), "down_mbps": mbps_number(a.down_bps),
        "up_mbps": mbps_number(a.up_bps),
        "capacity_override_bps": a.capacity_override_bps, "comment": i.comment,
        "tags": list(record.tags), "description_tags": list(record.description_tags),
        "classified": classified, "version": i.version, "updated_at": iso_utc(i.updated_at),
        "changes": list(record.changes),
    }  # fmt: skip
