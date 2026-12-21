"""Which stored region or site an entry of a file means (META-001, META-010, E.41).

An entry with a ``uuid`` means that record. Without one it is the record with
its name in its place: a region in its parent, a site in its region. A record
that only moved in the file has another place there. It is still the same one
when the file has that name once, and one record that the file may change has
it. An import may mean any record; a row that leaves out the place, where more
than one record or row has the name, must say which.

A record that another entry names by its UUID is never meant by a name, so an
old name is free for a new record. A retired record is never moved, and
``retired_problem`` words the one refusal of an entry that names it.

Dependencies:
    vakr.inventory.model: Entries and owners.

Safety:
    Pure: no I/O.

Example:
    >>> from vakr.inventory.model import FILE_OWNER
    >>> Scope(FILE_OWNER).importing, Scope(IMPORT_OWNER).importing
    (False, True)
"""

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from uuid import UUID

from vakr.domain.inventory import Site
from vakr.domain.ownership import ManagedBy
from vakr.domain.regions import Region
from vakr.inventory.model import IMPORT_OWNER, RegionEntry, SiteEntry


@dataclass(frozen=True, slots=True)
class Scope:
    """Who places the entries.

    Attributes:
        owner: Owner of what the file creates: ``FILE_OWNER``, or ``IMPORT_OWNER``.
    """

    owner: ManagedBy

    @property
    def importing(self) -> bool:
        """Whether an import places them, which changes only the fields a row gives.

        Args:
            None

        Returns:
            bool: ``True`` for ``IMPORT_OWNER``.

        Raises:
            None
        """
        return self.owner == IMPORT_OWNER


def retired_problem(kind: str, now: Site | Region, restore: str) -> str | None:
    """Say why an entry may not name a retired region or site (E.50 #12, #29).

    An import or a file restores nothing, also by UUID: an export leaves retired
    records out, so a file that names one is an old copy, and a person decides.

    Args:
        kind: ``region`` or ``site``.
        now: The stored record.
        restore: How a person restores it in vakr, such as its page in the web UI.

    Returns:
        str | None: The reason with the way out, or ``None`` when it is not retired.

    Raises:
        None
    """
    if not now.retired:
        return None
    if now.managed_by.is_source:  # only the source restores its record
        where = now.managed_by.label
        return f"{kind} {now.name!r} ({now.id}) is retired in {where}: restore it there"
    return f"{kind} {now.name!r} ({now.id}) is retired: rename or restore it first ({restore})"


@dataclass(frozen=True, slots=True)
class Spot[R]:
    """The record of one entry.

    Attributes:
        stored: The record as it is now, or ``None`` when the entry creates it.
        record: The record as the entry leaves it.
        values: The fields the entry sets.
    """

    stored: R | None
    record: R
    values: Mapping[str, object]


class Matcher[R: (Region, Site)]:
    """Finds the stored record of each region entry, or of each site entry."""

    def __init__(self, entries: Sequence[RegionEntry | SiteEntry], stored: Iterable[R],
                 scope: Scope, fold: Callable[[str], str]) -> None:  # fmt: skip
        """Index the stored records by name.

        Args:
            entries: Every entry of the kind.
            stored: Every stored record of the kind.
            scope: Who places the entries.
            fold: The form in which a name compares.

        Returns:
            None

        Raises:
            None
        """
        self._scope, self._fold = scope, fold
        self._by_id: dict[UUID, R] = {r.id: r for r in stored}
        claimed = {e.uuid for e in entries}
        self._by_name: dict[str, list[R]] = defaultdict(list)
        for record in self._by_id.values():
            if record.id not in claimed:
                self._by_name[fold(record.name)].append(record)
        self._used = Counter(fold(e.name) for e in entries)

    def find(self, entry: RegionEntry | SiteEntry, place: UUID | None
             ) -> tuple[R | None, str | None]:  # fmt: skip
        """Return the stored record an entry means.

        Args:
            entry: The entry.
            place: The parent or the region that it names.

        Returns:
            tuple[R | None, str | None]: The record (``None``: a new one), and why
            the entry does not say which.

        Raises:
            None
        """
        if entry.uuid is not None:
            return self._by_id.get(entry.uuid), None
        key, what = ("parent", "regions") if isinstance(entry, RegionEntry) else (
            "region", "sites")  # fmt: skip
        given = not self._scope.importing or key in entry.given
        name = self._fold(entry.name)
        alike = self._by_name.get(name, [])
        here = [r for r in alike if given and _place(r) == place]
        if here:
            return here[0], None
        free = [r for r in alike if not r.retired
                and (self._scope.importing or r.managed_by == self._scope.owner)]  # fmt: skip
        if len(free) == 1 and self._used[name] == 1:
            return free[0], None
        if given or not free:  # a new one, at the top; unless a retired one has the name there
            return next((r for r in alike if not given and _place(r) is None), None), None
        count = f"{len(free)} stored {what} have" if len(free) > 1 else f"several {what} here have"
        return None, f"{count} this name; give its {key} or its uuid"


def _place(record: Region | Site) -> UUID | None:
    """Return where a record is.

    Args:
        record: A region or a site.

    Returns:
        UUID | None: Its parent or its region.

    Raises:
        None
    """
    return record.parent_id if isinstance(record, Region) else record.region_id
