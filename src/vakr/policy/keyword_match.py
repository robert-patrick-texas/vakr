"""One description keyword and its matcher, for every source (META-012, E.15, E.48).

A description is split into tokens on every character that is not a letter or
digit. A *word* matches one token, without regard to case unless Match case is
on; *contains* finds its text anywhere in the description; a *pattern* is
E.15's ``re:`` and must match one whole token under the POLICY-005 bounds.
The configuration files, the packaged list and the database all build the
same ``Keyword``, so one matcher serves them all.

Dependencies:
    vakr.domain.keywords: The stored keyword and the match kinds.
    vakr.policy.patterns: Compiled, bounded patterns.

Safety:
    Pure. A keyword's text is untrusted: control characters are refused,
    a pattern passes ``regex_safety``, and descriptions longer than
    ``MAX_INPUT_LENGTH`` are never classified (``classify``).

Example:
    >>> tokenize("ISP: Carrier-X 1G ckt ABC12345")
    ('ISP', 'Carrier', 'X', '1G', 'ckt', 'ABC12345')
"""

import re
from dataclasses import dataclass, field
from enum import StrEnum

from vakr.domain.enums import InterestClass
from vakr.domain.keywords import MatchKind, StoredKeyword
from vakr.policy.errors import PolicyError, PolicyIssue, raise_if_any
from vakr.policy.patterns import Pattern, compile_pattern

_SPLIT = re.compile(r"[\W_]+")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
TAG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,63}")
"""What a keyword's tag may be."""


def tokenize(description: str) -> tuple[str, ...]:
    """Split a description on every character that is not a letter or digit.

    Args:
        description: Interface description, such as ``[WAN] MPLS primary``.

    Returns:
        tuple[str, ...]: Non-empty tokens in order, such as ``("WAN", "MPLS", "primary")``.

    Raises:
        None
    """
    return tuple(token for token in _SPLIT.split(description) if token)


class KeywordSource(StrEnum):
    """Where a keyword comes from (E.48): only the database's are edited on the page."""

    PACKAGED = "packaged"
    CONFIG = "config"
    DATABASE = "database"


@dataclass(frozen=True, slots=True)
class Keyword:
    """One validated description keyword and what it implies.

    Attributes:
        text: The keyword as configured, such as ``ISP`` or ``re:CKT[0-9]+``, or as stored.
        pattern: Compiled pattern, applied to one token at a time; ``None`` for contains.
        tag: Tag added when it matches, or ``None``.
        interest: Interest class it implies, never ``HIGH`` (E.42 #3), or ``None``.
        wan_circuit: Whether it puts the interface on the WAN page (E.48).
        sticky: Whether it makes the interface sticky.
        match: Word, contains or pattern.
        match_case: Letters must match in case (word and contains).
        source: Packaged, a configuration file, or the database.
        stored: The database record, for a keyword from the database.
    """

    text: str
    pattern: Pattern | None
    tag: str | None
    interest: InterestClass | None = None
    wan_circuit: bool = False
    sticky: bool = False
    match: MatchKind = MatchKind.WORD
    match_case: bool = False
    source: KeywordSource = KeywordSource.CONFIG
    stored: StoredKeyword | None = field(default=None, compare=False)

    def find(self, description: str, tokens: tuple[str, ...]) -> str | None:
        """Return what the keyword matched in a description, or ``None``.

        Args:
            description: The whole description, for contains.
            tokens: Its tokens (``tokenize``), for word and pattern.

        Returns:
            str | None: The token matched, or the keyword's text for contains.

        Raises:
            None
        """
        if self.pattern is not None:
            return next((t for t in tokens if self.pattern.matches(t)), None)
        if self.match_case:
            return self.text if self.text in description else None
        return self.text if self.text.casefold() in description.casefold() else None


def stored_keyword(record: StoredKeyword) -> Keyword:
    """Check a keyword from the database or the page and build its matcher (E.48).

    Args:
        record: The keyword.

    Returns:
        Keyword: The keyword, ready to match.

    Raises:
        PolicyError: Naming ``text`` or ``tag`` with the reason: a word that is not
            one word of letters and digits, a control character, or an unsafe pattern.
    """
    issues: list[PolicyIssue] = []
    pattern = None
    if _CONTROL.search(record.text):
        issues.append(PolicyIssue("text", "control characters are not allowed"))
    elif record.match is MatchKind.PATTERN:
        try:
            pattern = compile_pattern(f"re:{record.text}", "text")
        except PolicyError as exc:
            issues.extend(exc.issues)
    elif record.match is MatchKind.WORD:
        if tokenize(record.text) != (record.text,):
            issues.append(PolicyIssue("text", "a word is letters and digits only; use Contains"))
        else:
            prefix = "exact:" if record.match_case else ""
            pattern = compile_pattern(f"{prefix}{record.text}", "text")
    if record.tag is not None and not TAG.fullmatch(record.tag):
        issues.append(PolicyIssue("tag", "use 1-64 letters, digits, '.', '_', ':' or '-'"))
    raise_if_any(issues)
    return Keyword(record.text, pattern, record.tag, record.interest, record.wan_circuit,
                   record.sticky, record.match, record.match_case, KeywordSource.DATABASE,
                   record)  # fmt: skip
