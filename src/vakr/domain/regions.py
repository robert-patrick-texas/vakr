"""The ``Region`` record, and the rules its name follows (META-014, blueprint E.41).

A region groups sites, and may be inside another region: ``Americas`` holds
``Central``, which holds the site ``Dallas``. The record knows its parent only.
``vakr.domain.region_tree`` answers what needs every region: paths, inner
regions, and whether a move is allowed. ``vakr.domain.references`` reads the
text by which a person names one.

Two names are the same when they differ only in the case of the letters A to
Z. That is how SQLite's ``NOCASE`` compares, so the code, the unique index and
the migration agree.

Dependencies:
    dataclasses: A frozen, slotted record with ``__post_init__`` invariants.
    vakr.domain.checks, ownership: Shared invariant checks.

Safety:
    Pure. Lengths are checked where text enters vakr, as for a site (E.26).

Example:
    >>> from vakr.domain.ids import new_id
    >>> from vakr.domain.ownership import API_MANAGED
    >>> region = Region(new_id(RegionId), "Americas", API_MANAGED)
    >>> region.parent_id is None, fold_case(region.name)
    (True, 'americas')
"""

from collections.abc import Iterable
from dataclasses import dataclass
from string import ascii_lowercase, ascii_uppercase
from uuid import UUID

from vakr.domain.checks import require_bool, require_name, require_text, require_uuid
from vakr.domain.errors import ValidationError
from vakr.domain.hidden import same_form
from vakr.domain.ids import RegionId
from vakr.domain.ownership import ManagedBy, require_record

MAX_REGIONS = 1_000
"""Most regions in one file, and in all (E.41)."""

MAX_REGION_DEPTH = 16
"""Most levels of regions; a region with no parent is level 1 (E.41)."""

MAX_NAME_LENGTH = 255
"""Longest name of a region or a site (E.26)."""

MAX_REGION_CODE = 40
"""Longest region code (E.41)."""

PATH_SEPARATOR = ">"
"""Separates the names in a path such as ``Americas > Central`` (E.41 #6)."""

_NOCASE = str.maketrans(ascii_uppercase, ascii_lowercase)


def fold_case(text: str) -> str:
    """Return text in the form that compares without regard to case (E.41) or form (E.49).

    NFC first, so a name stored in another form before E.49 (or from hirdir) still
    matches the same name in a file, and an edit renames it once.

    Args:
        text: A name or a code.

    Returns:
        str: The text in NFC form, with the letters A to Z in lower case; every other
        character stays.

    Raises:
        None
    """
    return same_form(text).translate(_NOCASE)


def name_problem(name: str, stored: str | None = None) -> str | None:
    """Say why a region or a site may not take a name (E.41 #6).

    Args:
        name: The name an edit gives.
        stored: The name the record has now, or ``None`` for a new record.

    Returns:
        str | None: The reason, or ``None`` when the name is allowed. A stored
        name that holds the separator stays allowed.

    Raises:
        None
    """
    if PATH_SEPARATOR not in name or name == stored:
        return None
    return f"must not contain {PATH_SEPARATOR!r}, which separates the names in a path"


def join_path(names: Iterable[str]) -> str:
    """Write a path the way vakr shows it.

    Args:
        names: The names from the top region down.

    Returns:
        str: Such as ``Americas > Central``.

    Raises:
        None
    """
    return f" {PATH_SEPARATOR} ".join(names)


def loop_reason(names: Iterable[str]) -> str:
    """Describe a loop, naming no more regions than the longest allowed path and one.

    Args:
        names: The names from the top down; the first one is also the last.

    Returns:
        str: The reason that refuses it.

    Raises:
        None
    """
    found = list(names)
    shown = found[: MAX_REGION_DEPTH + 1] + ["..."] * (len(found) > MAX_REGION_DEPTH + 1)
    return f"would put a region inside itself: {join_path(shown)}"


@dataclass(frozen=True, slots=True)
class Region:
    """A group of sites, which may be inside another region (META-014).

    Attributes:
        id: Immutable region UUID.
        name: Display name; unique in its parent without regard to case.
        managed_by: Owning source.
        code: Optional short code such as ``AM``; may repeat.
        parent_id: The region it is inside, or ``None`` at the top.
        description: Free-form text.
        version: Optimistic-concurrency version.
        retired: Removed by an admin: the soft delete (META-009). It keeps its
            name; no site or region in use may be inside it.
        hid: The key of the same region in hirdir, if it is known (META-016).
    """

    id: RegionId
    name: str
    managed_by: ManagedBy
    code: str | None = None
    parent_id: RegionId | None = None
    description: str = ""
    version: int = 1
    retired: bool = False
    hid: UUID | None = None

    def __post_init__(self) -> None:
        """Validate the region.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field breaks its rule.
        """
        require_uuid(self.id, "id")
        require_name(self.name, "name")
        require_name(self.code, "code", optional=True)
        require_uuid(self.parent_id, "parent_id", optional=True)
        if self.parent_id == self.id:
            raise ValidationError("a region must not be inside itself", field="parent_id")
        require_text(self.description, "description")
        require_bool(self.retired, "retired")
        require_uuid(self.hid, "hid", optional=True)
        require_record(self.version, self.managed_by)
