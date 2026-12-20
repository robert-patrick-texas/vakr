"""Description keywords that admins keep in vakr's database (META-012, Appendix E.48).

NetOps marks interfaces in their descriptions: ``ISP: Carrier-X``, ``[WAN] MPLS``,
``shutdown - spare``. Besides the keywords of the configuration files and the
packaged ones (E.15), an admin keeps keywords on the Keywords page, by the API and
by the command line. They live in ``metadata.db``, so the peer copies them
(MPOS-003). A keyword matches a whole word, a text anywhere in the description, or
a pattern (``re:`` of E.15), and gives a tier, a tag, the WAN page, or sticky.

Dependencies:
    vakr.domain.checks, enums, errors, ids, timestamps: Shared invariant checks.

Safety:
    Pure. A keyword is untrusted text: its length is bounded here, and
    ``vakr.policy.keywords`` checks a pattern's safety before it is stored.

Example:
    >>> MatchKind("contains").value, MAX_KEYWORD_TEXT
    ('contains', 64)
"""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from vakr.domain.checks import (
    require_bool,
    require_enum,
    require_int,
    require_order,
    require_uuid,
)
from vakr.domain.enums import InterestClass
from vakr.domain.errors import ValidationError
from vakr.domain.ids import KeywordId
from vakr.domain.timestamps import require_utc

MAX_STORED_KEYWORDS = 256
"""Most keywords in the database, as in one configuration (E.48)."""
MAX_KEYWORD_TEXT = 64
"""Longest word or text; an ``ifAlias`` holds at most 64 characters (RFC 2863)."""
MAX_KEYWORD_PATTERN = 253
"""Longest pattern: E.15's 256 characters less the ``re:`` prefix (POLICY-005)."""


class MatchKind(StrEnum):
    """How a keyword matches a description (E.48)."""

    WORD = "word"
    CONTAINS = "contains"
    PATTERN = "pattern"


@dataclass(frozen=True, slots=True)
class StoredKeyword:
    """One description keyword in the database.

    Attributes:
        id: The keyword's UUID.
        text: The word, the text, or the pattern without ``re:``.
        match: Word, contains or pattern.
        match_case: Letters must match in case; word and contains only.
        interest: The tier it gives: Primary, Other or Ignored, or ``None``.
        tag: The tag it adds, or ``None``.
        wan_circuit: It puts the interface on the WAN page.
        sticky: It makes the interface sticky.
        created_at: When it was added (UTC).
        updated_at: When it last changed (UTC).
        version: Optimistic-concurrency version (DB-003).
    """

    id: KeywordId
    text: str
    match: MatchKind
    match_case: bool
    interest: InterestClass | None
    tag: str | None
    wan_circuit: bool
    sticky: bool
    created_at: datetime
    updated_at: datetime
    version: int = 1

    def __post_init__(self) -> None:
        """Validate the keyword's shape; ``vakr.policy.keywords`` checks the text.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field breaks its rule.
        """
        require_uuid(self.id, "id")
        require_enum(self.match, MatchKind, "match")
        longest = MAX_KEYWORD_PATTERN if self.match is MatchKind.PATTERN else MAX_KEYWORD_TEXT
        if not isinstance(self.text, str) or not 1 <= len(self.text) <= longest:
            raise ValidationError(f"use 1 to {longest} characters", field="text")
        for name in ("match_case", "wan_circuit", "sticky"):
            require_bool(getattr(self, name), name)
        if self.match_case and self.match is MatchKind.PATTERN:
            raise ValidationError("match case is for word and contains only", field="match_case")
        require_enum(self.interest, InterestClass, "interest", optional=True)
        if self.interest is InterestClass.HIGH:
            raise ValidationError("a keyword never gives High priority", field="interest")
        if self.tag is not None and (not isinstance(self.tag, str) or not self.tag):
            raise ValidationError("a tag is a non-empty text", field="tag")
        if self.interest is None and self.tag is None and not self.wan_circuit:
            raise ValidationError("set a tier, a tag or the WAN page", field="interest")
        require_utc(self.created_at, "created_at")
        require_utc(self.updated_at, "updated_at")
        require_order(self.created_at, self.updated_at, "updated_at")
        require_int(self.version, "version", minimum=1)
