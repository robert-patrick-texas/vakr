"""Rows of the ``dashboard`` table to and from records (UI-004, DASH-007, E.61 #3 and #21).

The page's content is one canonical-JSON column beside the ``widget_schema`` that wrote it.
Reading decodes it through ``vakr.domain.dashboard_page_codec``, which upgrades an older
schema, and every write stores the current one.

Dependencies:
    vakr.adapters.sqlite.encoding: UUIDs and times.
    vakr.domain: The record, its codec, ownership, and errors.

Safety:
    Messages name what is wrong with the content, never the content.

Example:
    >>> COLUMNS[0], len(COLUMNS)
    ('id', 14)
"""

import json
import sqlite3

from vakr.adapters.sqlite.encoding import blob_to_uuid, decode_time, encode_time
from vakr.domain.dashboard_page_codec import page_from_json, page_to_json
from vakr.domain.dashboards import WIDGET_SCHEMA, Dashboard, UnreadableDashboard, Visibility
from vakr.domain.enums import ManagedByKind
from vakr.domain.errors import StorageError, ValidationError
from vakr.domain.ids import DashboardId
from vakr.domain.json_values import canonical_json
from vakr.domain.ownership import ManagedBy

COLUMNS = (
    "id", "name", "description", "managed_by_kind", "managed_by_source", "visibility",
    "refresh_s", "widget_schema", "widgets", "created_by", "created_at", "updated_by",
    "updated_at", "version",
)  # fmt: skip


def page_text(d: Dashboard) -> str:
    """Encode what a dashboard is about and its widgets as canonical JSON text.

    Args:
        d: The dashboard.

    Returns:
        str: The JSON object.

    Raises:
        None
    """
    return canonical_json(page_to_json(d.about, d.widgets)).decode("utf-8")


def encode(d: Dashboard) -> tuple[object, ...]:
    """Encode a dashboard as a row in ``COLUMNS`` order.

    Args:
        d: The dashboard.

    Returns:
        tuple[object, ...]: The values.

    Raises:
        None
    """
    return (
        d.id.bytes, d.name, d.description, d.managed_by.kind.value, d.managed_by.source,
        d.visibility.value, d.refresh_s, WIDGET_SCHEMA, page_text(d), d.created_by,
        encode_time(d.created_at), d.updated_by, encode_time(d.updated_at), d.version,
    )  # fmt: skip


def decode(r: sqlite3.Row) -> Dashboard:
    """Decode a dashboard row, upgrading an older widget schema (DASH-007).

    Args:
        r: The row.

    Returns:
        Dashboard: The record.

    Raises:
        StorageError: If the row no longer forms a valid dashboard.
    """
    try:
        about, widgets = page_from_json(r["widget_schema"], json.loads(r["widgets"]))
        return Dashboard(
            id=DashboardId(blob_to_uuid(r["id"])),
            name=r["name"],
            description=r["description"],
            widgets=widgets,
            refresh_s=r["refresh_s"],
            managed_by=ManagedBy(ManagedByKind(r["managed_by_kind"]), r["managed_by_source"]),
            visibility=Visibility(r["visibility"]),
            created_by=r["created_by"],
            created_at=decode_time(r["created_at"]),
            updated_by=r["updated_by"],
            updated_at=decode_time(r["updated_at"]),
            version=r["version"],
            about=about,
        )
    except (ValueError, RecursionError) as exc:  # ValidationError is a ValueError
        reason = f": {exc}" if isinstance(exc, ValidationError) else ""
        raise StorageError(f"a stored dashboard is not valid{reason}", retryable=False) from None


def decode_or_name(r: sqlite3.Row) -> Dashboard | UnreadableDashboard:
    """Decode a row of the list, or name the page that this release cannot read (E.61 #21).

    Args:
        r: The row.

    Returns:
        Dashboard | UnreadableDashboard: The record, or its name with the reason.

    Raises:
        StorageError: If the row does not even hold a name and its dates.
    """
    try:
        return decode(r)
    except StorageError as exc:
        try:
            return UnreadableDashboard(DashboardId(blob_to_uuid(r["id"])), r["name"],
                                       r["description"], r["refresh_s"], r["updated_by"],
                                       decode_time(r["updated_at"]), r["version"],
                                       str(exc))  # fmt: skip
        except ValueError:
            raise exc from None
