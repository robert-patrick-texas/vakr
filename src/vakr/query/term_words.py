"""The terms of a selection in words, by the names of today (ADR-041, E.61 #7).

Dependencies:
    vakr.domain.device_terms: The terms.
    vakr.query.catalog_index: The inventory.

Safety:
    Display names only.

Example:
    >>> from vakr.adapters.memory import memory_uow_factory
    >>> from vakr.query.catalog_index import IndexCache
    >>> index = IndexCache(memory_uow_factory()).get()
    >>> terms_text(index, (DeviceTerm(TermBy.PATTERN, "*-rtr-*"),))
    'names like *-rtr-*'
"""

from collections.abc import Sequence

from vakr.domain.device_terms import UNKNOWN_KIND, DeviceTerm, TermBy
from vakr.domain.ids import DeviceId, GroupId, RegionId, SiteId, TagId
from vakr.query.catalog_index import CatalogIndex

EVERY_DEVICE = "every device"
_WORDS = {TermBy.OPERATOR: "organization", TermBy.PATTERN: "names like"}


def term_name(index: CatalogIndex, term: DeviceTerm) -> str | None:
    """Return the name of the record that a term holds.

    Args:
        index: The inventory.
        term: The term.

    Returns:
        str | None: The name of today, or the word of a kind or a pattern; ``None`` when the
        record is gone.

    Raises:
        None
    """
    by, value = term.by, term.value
    if isinstance(value, str):
        return value
    if by is TermBy.SITE:
        site = index.sites.get(SiteId(value))
        return index.site_label(site) if site else None
    if by is TermBy.REGION:
        region = index.regions.ref(RegionId(value))
        return region.path if region else None
    if by is TermBy.OPERATOR:
        said = (d.from_source for d in index.devices.values())
        return next((s.operator for s in said if s.operator_hid == value), None)
    held = {
        TermBy.DEVICE: lambda: index.devices.get(DeviceId(value)),
        TermBy.TAG: lambda: index.tags.get(TagId(value)),
        TermBy.GROUP: lambda: index.groups.get(GroupId(value)),
    }[by]()
    return held.name if held else None


def term_text(index: CatalogIndex, term: DeviceTerm) -> str:
    """Name a term as people read it.

    Args:
        index: The inventory.
        term: The term.

    Returns:
        str: Such as ``site Mesa DC1 (Americas > West)``; a record that is gone is named so.

    Raises:
        None
    """
    name = term_name(index, term)
    if name == UNKNOWN_KIND:
        return name
    word = {TermBy.OPERATOR: "organization", TermBy.PATTERN: "names like"}.get(
        term.by, term.by.value
    )
    return f"{word} {name}" if name else f"unknown {word}"


def terms_text(index: CatalogIndex, terms: Sequence[DeviceTerm]) -> str:
    """Describe a selection in words, for a heading.

    Args:
        index: The inventory.
        terms: The terms.

    Returns:
        str: Such as ``region Americas, names like *-core-*, without kind printer``.

    Raises:
        None
    """
    given = [term_text(index, t) for t in terms if not t.without] or [EVERY_DEVICE]
    taken = [f"without {term_text(index, t)}" for t in terms if t.without]
    return ", ".join((*given, *taken))
