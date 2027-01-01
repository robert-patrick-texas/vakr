"""Table specs of the catalog records: tags, groups, collectors, policies, regions, sites (DB-001).

The unique keys of regions and sites are written as their indexes are
(migration 0010), so a lookup uses the index: a region's name is unique in its
parent and a site's in its region, where ``x''`` stands for none (E.41).

Dependencies:
    vakr.adapters.sqlite.encoding, metadata.paging, metadata.specs.
    vakr.domain: Records, IDs, and canonical JSON.

Safety:
    Decoding builds frozen domain records, whose own checks reject a
    tampered row.

Example:
    >>> TAG.table, POLICY.order.columns, SITE.links[0].table
    ('tag', ('eval_order', 'name', 'id'), 'site_tag')
"""

import sqlite3
from uuid import UUID

from vakr.adapters.sqlite.encoding import blob_to_uuid, decode_time, encode_time, optional_uuid
from vakr.adapters.sqlite.metadata.paging import Clause, KeyOrder, Part
from vakr.adapters.sqlite.metadata.specs import (
    OWNER_COLUMNS,
    Link,
    Spec,
    UniqueKey,
    owner_of,
    owner_values,
    tag_ids,
)
from vakr.domain.catalog import Collector, Group, Tag
from vakr.domain.collector_choice import CollectorMode
from vakr.domain.control import CollectionPolicy
from vakr.domain.ids import CollectorId, GroupId, PolicyId, RegionId, SiteId, TagId
from vakr.domain.inventory import Site
from vakr.domain.json_values import canonical_json, parse_json_object
from vakr.domain.regions import Region
from vakr.ports.metadata.filters import CollectorFilter

_LABEL_COLUMNS = ("id", "name", "description", *OWNER_COLUMNS, "version")

TAG = Spec(
    "tag", "tag", _LABEL_COLUMNS,
    encode=lambda t: (t.id.bytes, t.name, t.description, *owner_values(t.managed_by), t.version),
    decode=lambda r, _: Tag(TagId(blob_to_uuid(r["id"])), r["name"], owner_of(r),
                            r["description"], r["version"]),
)  # fmt: skip

GROUP = Spec(
    "group", "device_group", _LABEL_COLUMNS,
    encode=lambda g: (g.id.bytes, g.name, g.description, *owner_values(g.managed_by), g.version),
    decode=lambda r, _: Group(GroupId(blob_to_uuid(r["id"])), r["name"], owner_of(r),
                              r["description"], r["version"]),
)  # fmt: skip


def collector_where(where: CollectorFilter | None) -> Clause:
    """Translate a ``CollectorFilter``; retired collectors are hidden by default (MPOS-012).

    Args:
        where: The filter, or ``None``.

    Returns:
        Clause: The ``WHERE`` fragment.

    Raises:
        None
    """
    return Clause() if where is not None and where.include_retired else Clause("enabled = 1")


COLLECTOR = Spec(
    "collector", "collector",
    ("id", "name", "position", "enabled", *OWNER_COLUMNS, "version", "retired_at", "starts"),
    encode=lambda c: (c.id.bytes, c.name, c.position, c.enabled, *owner_values(c.managed_by),
                      c.version, None if c.retired_at is None else encode_time(c.retired_at),
                      c.starts.value),
    decode=lambda r, _: Collector(
        CollectorId(blob_to_uuid(r["id"])), r["name"], r["position"], owner_of(r),
        bool(r["enabled"]), r["version"],
        None if r["retired_at"] is None else decode_time(r["retired_at"]),
        CollectorMode(r["starts"])),
    where=collector_where,
)  # fmt: skip

POLICY = Spec(
    "policy", "collection_policy",
    ("id", "name", "eval_order", "scope", "rules", "enabled", *OWNER_COLUMNS, "version"),
    encode=lambda p: (p.id.bytes, p.name, p.order, p.scope, canonical_json(p.rules).decode(),
                      p.enabled, *owner_values(p.managed_by), p.version),
    decode=lambda r, _: CollectionPolicy(
        PolicyId(blob_to_uuid(r["id"])), r["name"], r["eval_order"], r["scope"],
        parse_json_object(r["rules"].encode()), owner_of(r), bool(r["enabled"]), r["version"]),
    order=KeyOrder(("eval_order", "name", "id"), (Part.INTEGER, Part.TEXT, Part.UUID)),
)  # fmt: skip


def _blob(key: UUID | None) -> bytes | None:
    """Encode an optional ID.

    Args:
        key: The ID, if any.

    Returns:
        bytes | None: Its 16 bytes.

    Raises:
        None
    """
    return None if key is None else key.bytes


def _region(row: sqlite3.Row, column: str) -> RegionId | None:
    """Decode an optional region ID.

    Args:
        row: The row.
        column: The column that holds it.

    Returns:
        RegionId | None: The ID, if any.

    Raises:
        ValidationError: If the value is not a UUID.
    """
    key = optional_uuid(row[column])
    return None if key is None else RegionId(key)


BY_HID = UniqueKey(
    "hid", "hid = ? AND retired = 0", lambda r: (r.hid.bytes,) if r.hid and not r.retired else None
)
"""A record's key in hirdir, unique among the records of a table that are in use (META-016)."""

REGION = Spec(
    "region", "region",
    ("id", "name", "code", "parent_id", "description", *OWNER_COLUMNS, "version", "retired",
     "hid"),
    encode=lambda g: (g.id.bytes, g.name, g.code, _blob(g.parent_id), g.description,
                      *owner_values(g.managed_by), g.version, g.retired, _blob(g.hid)),
    decode=lambda r, _: Region(
        RegionId(blob_to_uuid(r["id"])), r["name"], owner_of(r), r["code"],
        _region(r, "parent_id"), r["description"], r["version"], bool(r["retired"]),
        optional_uuid(r["hid"])),
    references=lambda g: [("region", g.parent_id)] if g.parent_id else [],
    unique=(UniqueKey("name", "coalesce(parent_id, x'') = ? AND name = ? COLLATE NOCASE",
                      lambda g: (_blob(g.parent_id) or b"", g.name)),
            BY_HID),
)  # fmt: skip

SITE = Spec(
    "site", "site",
    ("id", "name", "code", "region_id", "time_zone", "description", *OWNER_COLUMNS, "version",
     "retired", "hid"),
    encode=lambda s: (s.id.bytes, s.name, s.code, _blob(s.region_id), s.time_zone, s.description,
                      *owner_values(s.managed_by), s.version, s.retired, _blob(s.hid)),
    decode=lambda r, links: Site(
        SiteId(blob_to_uuid(r["id"])), r["name"], r["code"], owner_of(r), _region(r, "region_id"),
        r["time_zone"], r["description"], tag_ids(links["tags"]), r["version"],
        bool(r["retired"]), optional_uuid(r["hid"])),
    links=(Link("tags", "site_tag", "site_id", "tag_id"),),
    references=lambda s: [*([("region", s.region_id)] if s.region_id else []),
                          *(("tag", t) for t in s.tags)],
    unique=(UniqueKey("name", "coalesce(region_id, x'') = ? AND name = ?",
                      lambda s: (_blob(s.region_id) or b"", s.name)),
            UniqueKey("code", "code = ? COLLATE NOCASE", lambda s: s.code and (s.code,)),
            BY_HID),
)  # fmt: skip
