"""Table specs of the catalog records: tags, groups, collectors, policies, and sites (DB-001).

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

from vakr.adapters.sqlite.encoding import blob_to_uuid
from vakr.adapters.sqlite.metadata.paging import KeyOrder, Part
from vakr.adapters.sqlite.metadata.specs import (
    OWNER_COLUMNS,
    Link,
    Spec,
    owner_of,
    owner_values,
    tag_ids,
)
from vakr.domain.catalog import Collector, Group, Tag
from vakr.domain.control import CollectionPolicy
from vakr.domain.ids import CollectorId, GroupId, PolicyId, SiteId, TagId
from vakr.domain.inventory import Site
from vakr.domain.json_values import canonical_json, parse_json_object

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

COLLECTOR = Spec(
    "collector", "collector", ("id", "name", "position", "enabled", *OWNER_COLUMNS, "version"),
    encode=lambda c: (c.id.bytes, c.name, c.position, c.enabled, *owner_values(c.managed_by),
                      c.version),
    decode=lambda r, _: Collector(CollectorId(blob_to_uuid(r["id"])), r["name"], r["position"],
                                  owner_of(r), bool(r["enabled"]), r["version"]),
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

SITE = Spec(
    "site", "site",
    ("id", "name", "code", "region", "time_zone", "description", *OWNER_COLUMNS, "version",
     "retired"),
    encode=lambda s: (s.id.bytes, s.name, s.code, s.region, s.time_zone, s.description,
                      *owner_values(s.managed_by), s.version, s.retired),
    decode=lambda r, links: Site(
        SiteId(blob_to_uuid(r["id"])), r["name"], r["code"], owner_of(r), r["region"],
        r["time_zone"], r["description"], tag_ids(links["tags"]), r["version"],
        bool(r["retired"])),
    links=(Link("tags", "site_tag", "site_id", "tag_id"),),
    references=lambda s: [("tag", t) for t in s.tags],
)  # fmt: skip
