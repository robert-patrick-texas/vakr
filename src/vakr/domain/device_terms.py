"""Which devices a section covers: a mix of terms, each with or without (ADR-041, E.61 #7).

A selection is a list of terms. A term names one device, a site, a region, an
organization, a kind, a tag, a group, or a name pattern. A device is chosen when a "with"
term covers it and no "without" term does. A list with no "with" term starts from every
device, so ``without kind printer`` alone means every device but the printers, and an empty
list means every device.

A term names a record by its ID, so a new name never breaks a page. Only a kind, which is
a word of the model catalog, and a pattern are text. A selection is worked out again at
each read: a new router joins a page of routers on its own.

Dependencies:
    dataclasses, enum, uuid: Frozen records and the closed vocabulary.
    vakr.domain.checks, errors, name_patterns: Shared checks.

Safety:
    IDs, a catalog word and a bounded pattern; nothing here is a secret.

Example:
    >>> DeviceTerm(TermBy.PATTERN, "*-rtr-*").without
    False
"""

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from vakr.domain.checks import require_bool, require_enum, require_name, require_uuid
from vakr.domain.errors import ValidationError
from vakr.domain.name_patterns import MAX_PATTERN_LENGTH

MAX_TERMS = 40
"""Terms of one section (Appendix E.61)."""
MAX_PATTERNS = 10
"""Name patterns among them: each one is matched against every device (Appendix E.61)."""
MAX_KIND_LENGTH = 64
UNKNOWN_KIND = "Kind not known"
"""The kind of a device whose model neither vakr nor hirdir names (E.60 #17)."""


class TermBy(StrEnum):
    """What a term names."""

    DEVICE = "device"
    SITE = "site"
    REGION = "region"  # with every region inside it (META-014)
    OPERATOR = "operator"  # the organization that runs the device, by its key in hirdir
    TAG = "tag"
    GROUP = "group"
    KIND = "kind"  # the type of the device's model, such as router (E.47, E.60 #17)
    PATTERN = "pattern"


TEXT_TERMS = frozenset({TermBy.KIND, TermBy.PATTERN})
"""The terms that hold a word; every other one holds an ID."""


@dataclass(frozen=True, slots=True)
class DeviceTerm:
    """One term of a selection.

    Attributes:
        by: What it names.
        value: The ID, or the word of a ``TEXT_TERMS`` term.
        without: Take these devices out, instead of adding them.
    """

    by: TermBy
    value: UUID | str
    without: bool = False

    def __post_init__(self) -> None:
        """Validate the term.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field breaks its rule.
        """
        require_enum(self.by, TermBy, "by")
        require_bool(self.without, "without")
        if self.by not in TEXT_TERMS:
            require_uuid(self.value, "id")
            return
        require_name(self.value, "text")
        most = MAX_PATTERN_LENGTH if self.by is TermBy.PATTERN else MAX_KIND_LENGTH
        if len(str(self.value)) > most:
            raise ValidationError(f"text must be at most {most} characters", field="text")


def require_terms(terms: object) -> None:
    """Require a selection within its bounds.

    Args:
        terms: Candidate tuple of terms.

    Returns:
        None

    Raises:
        ValidationError: If it is not a tuple of terms, is too long, or names a thing twice.
    """
    if not isinstance(terms, tuple) or len(terms) > MAX_TERMS:
        raise ValidationError(f"a section takes at most {MAX_TERMS} terms", field="devices")
    if not all(isinstance(t, DeviceTerm) for t in terms):
        raise ValidationError("devices must be terms", field="devices")
    if sum(t.by is TermBy.PATTERN for t in terms) > MAX_PATTERNS:
        raise ValidationError(f"a section takes at most {MAX_PATTERNS} patterns", field="devices")
    if len({(t.by, t.value) for t in terms}) != len(terms):
        raise ValidationError("a term is given only once", field="devices")
