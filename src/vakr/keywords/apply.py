"""Apply the keywords to the descriptions vakr has stored, at once and in batches (E.48).

When an admin adds, changes or removes a keyword, every interface's tags, tier
and flags from its description are worked out again from the ``ifAlias`` that
the last discovery stored. No SNMP request is made. The work reads the
interfaces in pages of ``BATCH``, one unit of work for each page, and writes
only the interfaces whose values change, as discovery does
(``update_observed``). A move into or out of Ignored writes
``interface.ignore`` or ``interface.unignore``, which the gaps report reads
(E.45 #25). The writes move the collection counter, so each collector
re-plans within one scheduler cycle and stops polling a newly Ignored
interface no later than its next plan.

Dependencies:
    vakr.policy.classify: The one matcher.
    vakr.inventory.catalog: Tag records for a keyword's tag.
    vakr.ports.metadata: Units of work.

Safety:
    Bounded: one page of at most ``BATCH`` interfaces in memory at a time.
    Audit summaries hold the interface name and the keyword's text, each cut
    short (``vakr.inventory.tier_events``).

Example:
    >>> BATCH
    500
"""

from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import datetime

from vakr.discovery.reconcile.persist import KEYWORD_TAG
from vakr.domain.errors import ConflictError, DuplicateError
from vakr.domain.ids import TagId
from vakr.domain.interfaces import Interface
from vakr.domain.ownership import API_MANAGED
from vakr.domain.paging import PageRequest
from vakr.inventory.catalog import ensure_tags
from vakr.inventory.tier_events import SHOWN, note_tier_move
from vakr.policy.classify import classify
from vakr.policy.keywords import KeywordSet
from vakr.ports.metadata import MetadataUnitOfWork, MetadataUnitOfWorkFactory

BATCH = 500
"""Interfaces read, and at most written, in one unit of work (E.48)."""
ATTEMPTS = 3
"""Attempts for a batch that collides with a discovery write (E.26)."""


def pages(uow: MetadataUnitOfWork, cursor: str | None) -> tuple[tuple[Interface, ...], str | None]:
    """Read one page of interfaces that are not retired.

    Args:
        uow: The open unit of work.
        cursor: Where the page starts; ``None`` for the first.

    Returns:
        tuple: The interfaces and the next cursor (``None`` after the last page).

    Raises:
        StorageError: If the store cannot be read.
    """
    page = uow.interfaces.list_page(PageRequest(BATCH, cursor))
    return tuple(page.items), page.next_cursor


def every_interface(factory: MetadataUnitOfWorkFactory) -> Iterator[Interface]:
    """Yield every interface that is not retired, one page at a time.

    Args:
        factory: Opens units of work.

    Returns:
        Iterator[Interface]: The interfaces, in the store's order.

    Raises:
        StorageError: If the store cannot be read.
    """
    cursor: str | None = None
    while True:
        with factory() as uow:
            found, cursor = pages(uow, cursor)
        yield from found
        if cursor is None:
            return


def _batch(uow: MetadataUnitOfWork, interfaces: tuple[Interface, ...], keywords: KeywordSet,
           actor: str, at: datetime) -> int:  # fmt: skip
    """Write the interfaces of one page whose keyword values change.

    Args:
        uow: The open unit of work; the caller commits.
        interfaces: The page.
        keywords: The effective keywords.
        actor: Who changed the keywords.
        at: When (UTC).

    Returns:
        int: How many interfaces changed.

    Raises:
        ConflictError, DuplicateError: If a discovery wrote first.
    """
    found = [(i, classify(i.if_alias, keywords)) for i in interfaces]
    ids: dict[str, TagId] = {}
    for name in sorted({t for _, c in found for t in c.tags}):
        ids[name] = next(iter(ensure_tags(uow, (name,), API_MANAGED, KEYWORD_TAG)))
    changed = 0
    for had, c in found:
        tags = frozenset(ids[t] for t in c.tags)
        if (tags, c.said) == (had.description_tags, had.from_description):
            continue
        later = max(at, had.updated_at)
        now = uow.interfaces.update_observed(
            replace(had, description_tags=tags, from_description=c.said, updated_at=later)
        )
        hit = c.interest
        why = f"by keyword {hit.keyword.text}" if hit else "no keyword gives a tier"
        note_tier_move(uow, had, now, actor=actor, at=at, why=why)
        changed += 1
    return changed


def apply_keywords(factory: MetadataUnitOfWorkFactory,
                   keywords: Callable[[MetadataUnitOfWork], KeywordSet], *, actor: str,
                   at: datetime) -> int:  # fmt: skip
    """Work out every stored description's keyword values again, in batches (E.48).

    Each batch reads the keywords afresh, through its own unit of work, so a change saved
    meanwhile is not undone, and the keywords and the interfaces come from one snapshot.

    Args:
        factory: Opens units of work.
        keywords: Reads the effective keywords, the database's included, through a unit of work.
        actor: Who changed the keywords.
        at: When (UTC).

    Returns:
        int: How many interfaces changed.

    Raises:
        ConflictError, DuplicateError: If one batch collided ``ATTEMPTS`` times.
        StorageError: If the store fails.
    """
    cursor: str | None = None
    total = 0
    while True:
        for attempt in range(1, ATTEMPTS + 1):
            try:
                with factory() as uow:
                    found, following = pages(uow, cursor)
                    changed = _batch(uow, found, keywords(uow), actor, at)
                    uow.commit()
                break
            except ConflictError, DuplicateError:
                if attempt == ATTEMPTS:
                    raise
        total += changed
        if following is None:
            return total
        cursor = following


def deciding(interface: Interface, keywords: KeywordSet) -> str | None:
    """Name the keyword that gives an interface the tier that counts, when no mark does.

    A circuit overrules a keyword's Ignored (E.48 #21), and then no
    keyword is named: the pages say "from its description".

    Args:
        interface: The interface.
        keywords: The effective keywords.

    Returns:
        str | None: The keyword's text, cut to ``SHOWN`` characters, or ``None``.

    Raises:
        None
    """
    said = interface.from_description.interest
    if interface.annotation.interest is not None or said is None or said is not interface.interest:
        return None
    hit = classify(interface.if_alias, keywords).interest
    return hit.keyword.text[:SHOWN] if hit else None


def match_counts(factory: MetadataUnitOfWorkFactory, keywords: KeywordSet) -> Counter[int]:
    """Count the interfaces that each keyword matches now, by its place in the list.

    Args:
        factory: Opens units of work.
        keywords: The effective keywords.

    Returns:
        Counter[int]: Interfaces matched, by the keyword's index in ``keywords``.

    Raises:
        StorageError: If the store cannot be read.
    """
    place = {id(k): n for n, k in enumerate(keywords.keywords)}
    counts: Counter[int] = Counter()
    for interface in every_interface(factory):
        counts.update(place[id(h.keyword)] for h in classify(interface.if_alias, keywords).hits)
    return counts
