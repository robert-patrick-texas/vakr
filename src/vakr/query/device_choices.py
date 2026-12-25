"""The terms that a person can choose devices by, found by a text (ADR-041, E.61 #20).

The editor of a custom page has one box for a device, a site, a region, an organization, a
kind, a tag, a group, or a pattern. This search answers it: what fits the text, each with
its name and the number of devices that it covers now.

Dependencies:
    vakr.domain: Terms.
    vakr.query.overview, page_devices, term_words: The devices, the test of a term, words.

Safety:
    Bounded: at most ``MAX_CHOICES`` answers. The text is a plain substring; only its
    ``*`` and ``?`` make a pattern, which never becomes a regular expression (SEC-019).

Example:
    >>> DEFAULT_CHOICES, MAX_CHOICES
    (20, 50)
"""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from vakr.domain.device_terms import UNKNOWN_KIND, DeviceTerm, TermBy
from vakr.domain.enums import AdminState
from vakr.domain.errors import ValidationError
from vakr.domain.ids import SiteId
from vakr.domain.name_patterns import MAX_PATTERN_LENGTH, require_pattern
from vakr.logic.natural import natural_key
from vakr.query.catalog_index import CatalogIndex
from vakr.query.device_kinds import kind_of
from vakr.query.overview import OverviewQueries
from vakr.query.page_devices import Selector
from vakr.query.term_words import term_name, term_text

DEFAULT_CHOICES = 20
MAX_CHOICES = 50


@dataclass(frozen=True, slots=True)
class DeviceChoice:
    """One term that fits the text.

    Attributes:
        by: What it names.
        id: The record's UUID; ``None`` for a kind and a pattern.
        text: The kind or the pattern; ``None`` for a record.
        label: The term as people read it, such as ``site Mesa DC1``.
        devices: How many devices it covers now.
    """

    by: Literal["device", "site", "region", "operator", "tag", "group", "kind", "pattern"]
    id: UUID | None
    text: str | None
    label: str
    devices: int


@dataclass(frozen=True, slots=True)
class DeviceChoices:
    """What fits a text.

    Attributes:
        rows: The first terms: a pattern that was typed with ``*`` or ``?``; else a whole name,
            then groups of devices, then single devices, and last the text as the start of a name.
        total: How many fit.
    """

    rows: tuple[DeviceChoice, ...]
    total: int


def device_choices(overview: OverviewQueries, text: str, limit: int = DEFAULT_CHOICES
                   ) -> DeviceChoices:  # fmt: skip
    """Find the terms that fit a text.

    Args:
        overview: The shared overview services.
        text: What a person typed; an empty text lists everything but patterns.
        limit: Most answers, 1 to ``MAX_CHOICES``.

    Returns:
        DeviceChoices: The first of them, with how many fit.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    index = overview.catalog.inventory()
    seen = overview.standing().kinds
    needle = text.strip()
    live = [d for d in index.devices.values() if d.admin_state is not AdminState.RETIRED]
    kinds = {kind_of(d, seen) for d in live}
    most = max(1, min(limit, MAX_CHOICES))
    fits, patterns = _records(index, kinds, needle.casefold()), list(_patterns(needle))
    if set("*?") & set(needle):
        found = [*patterns, *fits][:most]
    else:  # nobody asked for a pattern, and it may match nothing: it is the last one
        found = [*fits[: max(1, most - len(patterns))], *patterns][:most]
    rows = []
    for term, label in found:
        selector = Selector(index, (term,), lambda: seen)
        count = sum(selector.covers(d, d.site_id) for d in live)
        word = term.value if isinstance(term.value, str) else None
        record = term.value if isinstance(term.value, UUID) else None
        rows.append(DeviceChoice(term.by.value, record, word, label, count))
    return DeviceChoices(tuple(rows), len(fits) + len(patterns))


def _patterns(needle: str) -> Iterator[tuple[DeviceTerm, str]]:
    """Offer the text as a pattern: as typed, or as the start of a name.

    Args:
        needle: The text, trimmed.

    Yields:
        tuple[DeviceTerm, str]: At most one term, with its label.

    Raises:
        None: A text that can't be a pattern gives none.
    """
    if not needle or len(needle) >= MAX_PATTERN_LENGTH:
        return
    text = needle if set("*?") & set(needle) else f"{needle}*"
    try:
        yield DeviceTerm(TermBy.PATTERN, require_pattern(text, "q")), f"names like {text}"
    except ValidationError:  # a character that can't be seen: no device has it either
        return


def _records(index: CatalogIndex, kinds: Iterable[str], needle: str
             ) -> list[tuple[DeviceTerm, str]]:  # fmt: skip
    """List the records and the kinds whose name holds the text.

    Args:
        index: The inventory.
        kinds: The kinds of the devices.
        needle: The text, case-folded.

    Returns:
        list[tuple[DeviceTerm, str]]: What has the whole text as its name first, then groups of
        devices, and single devices last, each in natural order of its label.

    Raises:
        None
    """
    said = {d.from_source.operator_hid for d in index.devices.values()}
    words = {k if k == UNKNOWN_KIND else k.casefold() for k in kinds}
    groups = [
        *(DeviceTerm(TermBy.SITE, s.id) for s in index.sites.values() if not s.retired),
        *(DeviceTerm(TermBy.REGION, r.id) for r in index.regions.regions if not r.retired),
        *(DeviceTerm(TermBy.OPERATOR, hid) for hid in said if hid is not None),
        *(DeviceTerm(TermBy.KIND, word) for word in words),
        *(DeviceTerm(TermBy.TAG, t) for t in index.tags),
        *(DeviceTerm(TermBy.GROUP, g) for g in index.groups),
    ]
    singles = [DeviceTerm(TermBy.DEVICE, d.id) for d in index.devices.values()
               if d.admin_state is not AdminState.RETIRED]  # fmt: skip
    out = []
    for terms in (groups, singles):
        named = [(t, term_text(index, t)) for t in terms]
        # the name alone: the label's first word is the sort of term, which nobody searches for
        fits = [(t, label) for t, label in named
                if needle in (term_name(index, t) or "").casefold()]  # fmt: skip
        out += sorted(fits, key=lambda item: natural_key(item[1]))
    return sorted(out, key=lambda item: _own_name(index, item[0]).casefold() != needle)


def _own_name(index: CatalogIndex, term: DeviceTerm) -> str:
    """Return the name that a person knows a record by: a site or a region without its path.

    Args:
        index: The inventory.
        term: The term.

    Returns:
        str: Such as ``Mesa`` for ``Mesa (Americas > West)`` and ``West`` for ``Americas > West``.

    Raises:
        None
    """
    if term.by is TermBy.SITE and isinstance(term.value, UUID):
        site = index.sites.get(SiteId(term.value))
        return site.name if site else ""
    name = term_name(index, term) or ""
    return name.rsplit(" > ", 1)[-1] if term.by is TermBy.REGION else name
