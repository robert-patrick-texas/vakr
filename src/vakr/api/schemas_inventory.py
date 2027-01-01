"""Shapes of the manual inventory endpoints: device records, and what other bodies share (27.4).

Bodies use the keys of ``inventory.toml`` (``address``, ``interval =
"60s"``, ``wan_circuit``), so the file, the CLI, and the API describe a
device the same way; the bounds here only spare the service obviously bad
input, and ``vakr.inventory.edits`` applies the file's own rules to the
rest. In a ``PATCH``, an absent field keeps its value and ``null`` clears
it (an optional field) or resets it to its default (a flag, tags, or the
comment). Unknown fields are refused rather than ignored.

Dependencies:
    pydantic: Body and answer models.
    vakr.domain: Enums and bounds.
    vakr.inventory.edits: Records and the bulk bound.

Safety:
    Answers name a credential reference only, never a secret (SEC-001).

Example:
    >>> DeviceCreate(name="edge9", address="192.0.2.9").admin_state is None
    True
"""

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from vakr.domain.enums import (
    AddressFamily,
    AdminState,
    DeviceForm,
    ManagedByKind,
    ReachabilityStrategy,
)
from vakr.domain.hidden import typed_length
from vakr.domain.references import MAX_REFERENCE
from vakr.inventory.decided import open_to_an_admin
from vakr.inventory.edits.records import DeviceRecord
from vakr.inventory.errors import Issue
from vakr.inventory.parse_fields import MAX_COMMENT, MAX_NAME
from vakr.policy.reader import MAX_LIST_LENGTH
from vakr.query.jsonable import iso_utc

_STRICT = ConfigDict(extra="forbid")


def nfc_at_most(limit: int) -> AfterValidator:
    """Bound a typed text by its length in NFC form, as vakr keeps it (E.49 #30, E.50).

    Args:
        limit: Most characters in NFC form.

    Returns:
        AfterValidator: The check; the text stays as sent, for ``typed_name`` to judge.

    Raises:
        None
    """

    def check(text: str) -> str:
        """Refuse a text longer than ``limit`` in NFC form.

        Args:
            text: The text as sent; the body's own bound keeps it small.

        Returns:
            str: The text, unchanged.

        Raises:
            ValueError: If it is too long.
        """
        if typed_length(text) > limit:
            raise ValueError(f"must be at most {limit} characters")
        return text

    return AfterValidator(check)


Name = Annotated[str, Field(min_length=1, json_schema_extra={"maxLength": MAX_NAME}),
                 nfc_at_most(MAX_NAME)]  # fmt: skip
"""A name, counted in NFC form; ``api.max_body_bytes`` bounds the text as sent (E.50)."""
Reference = Annotated[str, Field(min_length=1, max_length=MAX_REFERENCE)]
"""Names a region or a site: its name, code, path, or UUID (E.41)."""
Labels = Annotated[list[Annotated[str, Field(min_length=1, max_length=64)]],
                   Field(max_length=MAX_LIST_LENGTH)]  # fmt: skip
Duration = Annotated[str, Field(min_length=1, max_length=32, description="Such as 60s, 5m, 1h.")]
Comment = Annotated[str, Field(max_length=MAX_COMMENT)]
Settable = Literal["enabled", "maintenance", "ping", "disabled"]
"""Admin states an edit sets; ``DELETE`` retires (META-009). ``ping``: ICMP only (E.44)."""


class _DeviceFields(BaseModel):
    """The optional ``[[devices]]`` keys."""

    model_config = _STRICT
    site: Reference | None = Field(default=None, description="A site's name, code, path, or UUID.")
    credential: Name | None = Field(default=None, description="SNMP credential name, not secret.")
    tags: Labels | None = None
    groups: Labels | None = None
    comment: Comment | None = None
    admin_state: Settable | None = Field(default=None, description="ping: ICMP only; SNMP "
                                         "polling and discovery stop (E.44).")  # fmt: skip
    interval: Duration | None = Field(default=None, description="Poll interval override.")
    discovery_interval: Duration | None = None
    reachability: ReachabilityStrategy | None = None
    address_family: AddressFamily | None = None


class DeviceCreate(_DeviceFields):
    """Body of ``POST /api/v1/devices``."""

    name: Name
    address: Name = Field(description="IP literal or DNS name to poll.")


class DevicePatch(_DeviceFields):
    """Body of ``PATCH /api/v1/devices/{uuid}``: ``version`` plus what changes."""

    version: int = Field(ge=1, description="The version this change is based on (DB-003).")
    name: Name | None = None
    address: Name | None = None


class FieldNote(BaseModel):
    """Advice about one field that did not block the change."""

    field: str
    message: str


class DeviceRecordOut(BaseModel):
    """A device's editable record, as the record endpoint and every write answer it."""

    id: UUID
    name: str
    address: str
    address_family: AddressFamily | None
    site: str | None
    site_id: UUID | None
    credential: str | None
    tags: list[str]
    groups: list[str]
    comment: str
    admin_state: AdminState = Field(description="The state that counts: the most restrictive "
                                    "polling of the two layers (ADR-040).")  # fmt: skip
    maintenance: bool = Field(description="The Maintenance mark: either layer says maintenance.")
    own_admin_state: AdminState = Field(description="vakr's own state, a running status that an "
                                        "operator sets on any device (ADR-040).")  # fmt: skip
    source_admin_state: AdminState | None = Field(description="The source's: inventory.toml's or "
                                                  "hirdir's (ping from contract 1.1.0, E.45); "
                                                  "null: it gives none.")  # fmt: skip
    hid: UUID | None = Field(description="The device's key in hirdir (META-016).")
    hostname: str | None = Field(description="From hirdir, as are `fqdn`, `operator` and `form`.")
    fqdn: str | None
    operator_hid: UUID | None
    operator: str | None = Field(description="The label of the operator that runs it.")
    form: DeviceForm | None
    interval: str | None
    discovery_interval: str | None
    reachability: ReachabilityStrategy | None
    collectors_off: list[str] = Field(description="Collectors that send it nothing, by name; set "
                                      "with `/devices/collector` (MPOS-009).")  # fmt: skip
    collectors_ping_only: list[str] = Field(description="Collectors that only ping it.")
    managed_by: ManagedByKind
    managed_by_source: str = Field(description="The managing file, or `api`.")
    editable: bool = Field(description="False when a file manages it (META-008).")
    closed_fields: list[str] = Field(description="Fields that hirdir decides (META-020).")
    created_at: datetime
    updated_at: datetime
    version: int
    changes: list[str] = Field(description="What this write changed; empty for a read.")
    warnings: list[FieldNote]


def notes(issues: tuple[Issue, ...]) -> list[dict[str, str]]:
    """Return warnings as ``FieldNote`` objects.

    Args:
        issues: Warnings by field.

    Returns:
        list[dict[str, str]]: One object per warning.

    Raises:
        None
    """
    return [{"field": f"body.{i.path}", "message": i.reason} for i in issues]


def text_of(key: UUID | None) -> str | None:
    """Return an optional key as JSON text.

    Args:
        key: The key, if any.

    Returns:
        str | None: Its text.

    Raises:
        None
    """
    return None if key is None else str(key)


def device_json(record: DeviceRecord) -> dict[str, Any]:
    """Return a device record as the ``DeviceRecordOut`` JSON object.

    Args:
        record: The record.

    Returns:
        dict[str, Any]: Times in UTC ``Z`` (TIME-004).

    Raises:
        None
    """
    d, owner = record.stored.device, record.stored.device.managed_by
    said, (editable, shut) = d.from_source, open_to_an_admin("device", owner)
    seconds = (d.poll_interval_s, d.discovery_interval_s)
    interval, discovery = (None if s is None else f"{s}s" for s in seconds)
    return {
        "id": str(d.id), "name": d.name, "address": d.poll_address,
        "address_family": d.address_family, "site": record.stored.site,
        "site_id": str(d.site_id) if d.site_id else None, "credential": d.credential_ref,
        "tags": list(record.stored.tags), "groups": list(record.stored.groups),
        "comment": d.comment, "admin_state": d.admin_state, "maintenance": d.in_maintenance,
        "own_admin_state": d.own_admin_state,
        "source_admin_state": said.admin_state, "hid": text_of(d.hid), "hostname": said.hostname,
        "fqdn": said.fqdn, "operator_hid": text_of(said.operator_hid), "operator": said.operator,
        "form": said.form, "interval": interval,
        "discovery_interval": discovery, "reachability": d.reachability,
        "collectors_off": list(record.stored.collectors_off),
        "collectors_ping_only": list(record.stored.collectors_ping_only),
        "managed_by": owner.kind.value, "managed_by_source": owner.source,
        "editable": editable, "closed_fields": shut, "created_at": iso_utc(d.created_at),
        "updated_at": iso_utc(d.updated_at), "version": d.version,
        "changes": list(record.changes), "warnings": notes(record.warnings),
    }  # fmt: skip
