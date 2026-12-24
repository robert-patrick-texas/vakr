"""The replicated set of the metadata store: its tables, bounds, and the snapshot check (MPOS-003).

A peer applies a pulled snapshot only when it is complete, its columns are
this node's, and it hashes to the digest the primary advertised. Two nodes
on releases with different columns are therefore refused, never copied
half (ADR-024).

Dependencies:
    hashlib: The snapshot digest.
    vakr.adapters.sqlite.metadata.replica_rows: Modes and the row encoding.

Safety:
    Pure. ``TABLES`` is the allowlist of table names the replica's SQL uses.

Example:
    >>> TABLES[0], len(TABLES)
    (('tag', 'upsert'), 22)
"""

import hashlib
from collections.abc import Callable, Mapping, Sequence

from vakr.adapters.sqlite.metadata.replica_rows import (
    APPEND,
    MEMBERS,
    MIRROR,
    PRUNE,
    UPSERT,
    hash_rows,
)
from vakr.domain.errors import ValidationError
from vakr.ports.metadata.replica import Cell, ReplicaPage

TABLES: tuple[tuple[str, str], ...] = (
    ("tag", UPSERT), ("device_group", UPSERT), ("region", PRUNE), ("site", UPSERT),
    ("site_tag", MEMBERS),
    ("collector", UPSERT), ("collection_policy", UPSERT), ("device", UPSERT),
    ("device_tag", MEMBERS), ("device_group_member", MEMBERS), ("interface", UPSERT),
    ("interface_tag", MEMBERS), ("identity_history", APPEND), ("local_user", UPSERT),
    ("dashboard", MIRROR), ("identity_review", UPSERT),
    ("inventory_read", MIRROR), ("inventory_value", MIRROR), ("inventory_change", MIRROR),
    ("catalog_vendor", MIRROR), ("catalog_entry", MIRROR), ("description_keyword", MIRROR),
    ("site_device_order", MIRROR), ("display_setting", MIRROR),
)  # fmt: skip
"""Replicated tables, parents first, and how each is applied."""
UNIQUE_TEXTS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "tag": ((), ("name",)), "device_group": ((), ("name",)), "collector": ((), ("name",)),
    "collection_policy": ((), ("name",)), "device": ((), ("name",)),
    "dashboard": ((), ("name",)), "local_user": ((), ("username",)),
    "region": (("parent_id",), ("name",)), "site": (("region_id",), ("name", "code")),
    "description_keyword": (("match_kind",), ("text",)),
}  # fmt: skip
"""Unique keys besides the ID: the columns that scope a key, and the texts in it (E.41)."""
MAX_PAGE_ROWS = 1000
MAX_SNAPSHOT_ROWS = 500_000
"""Bound of the whole replicated set; far above the 4,000-device design point (E.13)."""


def verified(
    snapshot: Mapping[str, tuple[ReplicaPage, ...]],
    digest: str,
    columns: Callable[[str], tuple[str, ...]],
) -> dict[str, list[Sequence[Cell]]]:
    """Check completeness, columns, and the digest; return each table's rows.

    Args:
        snapshot: Pages by table.
        digest: Advertised digest.
        columns: This node's columns of a table.

    Returns:
        dict[str, list[Sequence[Cell]]]: Encoded rows by table.

    Raises:
        ValidationError: On any mismatch.
    """
    check, rows = hashlib.sha256(), {}
    for table, _ in TABLES:
        pages = snapshot.get(table)
        if pages is None:
            raise ValidationError(f"the snapshot has no {table} pages")
        cols = columns(table)
        if any(p.columns != cols for p in pages):
            raise ValidationError(f"the primary's {table} columns differ from this node's; "
                                  "run the same vakr release on both nodes")  # fmt: skip
        rows[table] = [r for p in pages for r in p.rows]
        hash_rows(check, table, rows[table])
    if check.hexdigest() != digest:
        raise ValidationError("the pulled metadata does not match the primary's digest; "
                              "it changed during the pull and is pulled again")  # fmt: skip
    return rows
