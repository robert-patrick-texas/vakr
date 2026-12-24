"""Overview widgets computed from rows and the index: device counts and quick filters (12.2).

``summary`` counts devices per bucket, per E.2 status label (most severe
first), and per freshness of the newest evidence (TIME-005): fresh, stale,
or never observed. ``filter_options`` lists the quick-filter choices of
12.2 widget 8: carriers, sites, regions, tags, groups, and the WAN circuit
count. A retired record gives no choice, for the list behind it would be empty
(E.54 #7).

Dependencies:
    vakr.query.listing, catalog_index, catalog_scope, overview_views: Counts, index, the
    interfaces that a list shows with no filter, views.

Safety:
    Pure.

Example:
    >>> summary([], False).total
    0
"""

from collections import Counter
from collections.abc import Iterable
from uuid import UUID

from vakr.domain.regions import join_path
from vakr.logic.natural import natural_key
from vakr.query.catalog_index import CatalogIndex
from vakr.query.catalog_scope import InterfaceScope
from vakr.query.listing import bucket_counts
from vakr.query.overview_views import DeviceSummary, FilterOptions, StateCount
from vakr.query.views import DeviceRow


def state_counts(rows: Iterable[DeviceRow]) -> tuple[StateCount, ...]:
    """Count devices per status label, the most severe first.

    Args:
        rows: Device rows.

    Returns:
        tuple[StateCount, ...]: One count for each label shown.

    Raises:
        None
    """
    labels = Counter(
        (
            r.status.severity,
            r.status.label,
            r.status.bucket.value,
            r.status.color.value,
            r.status.icon,
        )
        for r in rows
    )
    return tuple(
        StateCount(label, bucket, color, icon, n)
        for (_, label, bucket, color, icon), n in sorted(labels.items())
    )


def summary(rows: list[DeviceRow], truncated: bool) -> DeviceSummary:
    """Count devices per bucket, per status label, and per freshness.

    Args:
        rows: Every device row (retired excluded).
        truncated: Whether the inventory read was cut short.

    Returns:
        DeviceSummary: The counts.

    Raises:
        None
    """
    fresh = sum(1 for r in rows if r.freshness.value == "fresh")
    never = sum(1 for r in rows if r.observed_at is None)
    return DeviceSummary(
        len(rows),
        bucket_counts(rows),
        state_counts(rows),
        fresh,
        len(rows) - fresh - never,
        never,
        truncated,
    )


def filter_options(index: CatalogIndex) -> FilterOptions:
    """List the quick-filter choices (12.2 widget 8), retired records left out.

    Args:
        index: The inventory.

    Returns:
        FilterOptions: Carriers, sites, regions, tags, groups, and the WAN circuit count.

    Raises:
        None
    """
    listed = InterfaceScope().select(index)
    carriers = {i.annotation.carrier for i in listed if i.annotation.carrier}

    def pairs(choices: Iterable[tuple[UUID, str]]) -> tuple[tuple[str, str], ...]:
        """Return the choices in natural order of their text.

        Args:
            choices: The UUID and the text of each record.

        Returns:
            tuple: The pairs.

        Raises:
            None
        """
        ordered = sorted(choices, key=lambda c: natural_key(c[1]))
        return tuple((str(key), text) for key, text in ordered)

    return FilterOptions(
        tuple(sorted(carriers, key=natural_key)),
        pairs((s.id, index.site_label(s)) for s in index.sites.values() if not s.retired),
        pairs((r.id, join_path(index.regions.names(r.id)))
              for r in index.regions.regions if not r.retired),
        pairs((t.id, t.name) for t in index.tags.values()),
        pairs((g.id, g.name) for g in index.groups.values()),
        sum(1 for i in listed if i.on_wan_page),
    )  # fmt: skip
