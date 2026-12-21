"""Description keywords: tokenising, validation, and the effective list (META-012, E.15, E.48).

A description is split into tokens on every character that is not a letter
or digit, so ``WAN-ISP_Carrier`` gives ``WAN``, ``ISP``, ``Carrier``. A
keyword matches in one of three ways (E.48): a *word* is one such token,
matched without regard to case (``ISP``) or with it (``exact:ISP`` in a
file, Match case on the page); *contains* finds its text anywhere in the
description, such as ``shutdown``; a *pattern* (``re:CKT[0-9]+`` in a file)
must match one whole token under the POLICY-005 bounds. A word containing
other characters could never match a token, so it is rejected rather than
silently ignored. This one matcher serves every source.

The packaged keywords are ISP, WAN, and UPLINK (Appendix E.15). The
configuration loader appends operator keywords to them, or uses only the
operator's when ``use_default_keywords = false``. The keywords that admins
keep in the database come last (``with_stored``).

Dependencies:
    vakr.config: The effective configuration and the packaged catalog.
    vakr.domain.keywords: The stored keyword and the match kinds.
    vakr.policy.keyword_match: One keyword and its matcher.
    vakr.policy.patterns: Keyword patterns.

Safety:
    Pure apart from reading the packaged catalog once (cached). A keyword's
    text is untrusted: its length is bounded and a pattern must be safe.

Example:
    >>> tokenize("ISP: Carrier-X 1G ckt ABC12345")
    ('ISP', 'Carrier', 'X', '1G', 'ckt', 'ABC12345')
"""

from dataclasses import dataclass, replace
from functools import cache, lru_cache

from vakr.config import project
from vakr.config.loader import EffectiveConfig
from vakr.domain.enums import InterestClass
from vakr.domain.keywords import MAX_STORED_KEYWORDS, MatchKind, StoredKeyword
from vakr.policy.errors import PolicyError, PolicyIssue, raise_if_any
from vakr.policy.keyword_match import TAG, Keyword, KeywordSource, stored_keyword, tokenize
from vakr.policy.patterns import PatternKind, compile_pattern
from vakr.policy.reader import TableReader
from vakr.ports.metadata import MetadataUnitOfWork

__all__ = ["Keyword", "KeywordSet", "KeywordSource", "keywords_from_config", "packaged_keywords",
           "parse_keywords", "stored_keyword", "tokenize"]  # fmt: skip

KEYWORDS_KEY = "interface_classification.keywords"
USE_DEFAULTS_KEY = "interface_classification.use_default_keywords"
MAX_KEYWORDS = 256
"""Most keywords one configuration may define."""

_ENTRY_KEYS = ("keyword", "tag", "interest", "wan_circuit", "sticky")
KEYWORD_INTERESTS = (InterestClass.PRIMARY.value, InterestClass.SECONDARY.value)
"""Tiers a keyword may give; only a person or the file gives High priority (E.42 #3)."""

_checked = lru_cache(maxsize=MAX_STORED_KEYWORDS)(stored_keyword)
"""``stored_keyword``, once per record: each device's plan and discovery read the list again."""


@dataclass(frozen=True, slots=True)
class KeywordSet:
    """The effective keyword list, in configuration order.

    Attributes:
        keywords: Packaged keywords first (unless disabled), then the operator's.
        use_defaults: Value of ``interface_classification.use_default_keywords``.
    """

    keywords: tuple[Keyword, ...] = ()
    use_defaults: bool = True

    def with_stored(self, stored: tuple[StoredKeyword, ...]) -> KeywordSet:
        """Append the database's keywords, which come last and so win a tie (E.48).

        A stored keyword that no longer passes the checks, such as a pattern
        that a stricter release refuses, is left out rather than stopping discovery.

        Args:
            stored: The keywords from the database.

        Returns:
            KeywordSet: This list, then the valid stored keywords.

        Raises:
            None
        """
        found = []
        for record in stored:
            try:
                found.append(_checked(record))
            except PolicyError:
                continue
        return KeywordSet((*self.keywords, *found), self.use_defaults)

    def in_force(self, uow: MetadataUnitOfWork) -> KeywordSet:
        """Return every keyword in force: this list, then the database's (E.48 #22, E.50).

        The one reader of the database's keywords for the collector's plans, discovery,
        ``vakr-api`` and ``vakr policy explain``, so all of them match alike.

        Args:
            uow: An open unit of work.

        Returns:
            KeywordSet: This list, then at most ``MAX_STORED_KEYWORDS`` stored keywords.

        Raises:
            StorageError: If the store cannot be read.
        """
        return self.with_stored(uow.keywords.list_all(limit=MAX_STORED_KEYWORDS))


def _keyword(entry: object, path: str, issues: list[PolicyIssue]) -> Keyword | None:
    """Validate one keyword table.

    Args:
        entry: The table as loaded.
        path: Dotted location of the entry.
        issues: List that problems are appended to.

    Returns:
        Keyword | None: The keyword, or ``None`` when it has problems.

    Raises:
        None
    """
    before = len(issues)
    reader = TableReader(entry, path, issues, _ENTRY_KEYS)
    text = reader.text("keyword", required=True)
    tag = reader.text("tag", required=True)
    interest = reader.choice("interest", KEYWORD_INTERESTS)
    wan_circuit, sticky = reader.boolean("wan_circuit"), reader.boolean("sticky")
    pattern = None
    try:
        pattern = None if text is None else compile_pattern(text, reader.at("keyword"))
    except PolicyError as exc:
        issues.extend(exc.issues)
    if (
        pattern
        and pattern.kind is not PatternKind.REGEX
        and tokenize(pattern.body) != (pattern.body,)
    ):
        reader.problem("keyword", "a keyword is one word of letters and digits; use re: otherwise")
    if tag is not None and not TAG.fullmatch(tag):
        reader.problem("tag", "use 1-64 letters, digits, '.', '_', ':' or '-'")
    if len(issues) > before or pattern is None or text is None or tag is None:
        return None
    level = InterestClass(interest) if interest else None
    kind = MatchKind.PATTERN if pattern.kind is PatternKind.REGEX else MatchKind.WORD
    return Keyword(text, pattern, tag, level, bool(wan_circuit), bool(sticky), kind,
                   pattern.kind is PatternKind.EXACT)  # fmt: skip


def parse_keywords(entries: object, path: str, use_defaults: bool = True) -> KeywordSet:
    """Validate a keyword list as loaded from configuration.

    Args:
        entries: List of keyword tables.
        path: Dotted location of the list, for error messages.
        use_defaults: Whether the list already includes the packaged keywords.

    Returns:
        KeywordSet: The validated keywords, in order.

    Raises:
        PolicyError: Listing every invalid entry with its path.
    """
    issues: list[PolicyIssue] = []
    if not isinstance(entries, list) or len(entries) > MAX_KEYWORDS:
        raise PolicyError([PolicyIssue(path, f"expected at most {MAX_KEYWORDS} keyword tables")])
    found = [kw for i, e in enumerate(entries) if (kw := _keyword(e, f"{path}[{i}]", issues))]
    raise_if_any(issues)
    return KeywordSet(tuple(found), use_defaults)


def keywords_from_config(config: EffectiveConfig) -> KeywordSet:
    """Return the effective keyword list from loaded configuration.

    The loader has already applied ``use_default_keywords``: with ``true``
    the list is the packaged keywords followed by the operator's, with
    ``false`` only the operator's (Appendix E.15).

    Args:
        config: Effective configuration from ``load_effective_config``.

    Returns:
        KeywordSet: Validated keywords.

    Raises:
        PolicyError: If a keyword is invalid or its ``re:`` pattern is unsafe.
    """
    use_defaults = bool(config.get(USE_DEFAULTS_KEY, True))
    found = parse_keywords(config.get(KEYWORDS_KEY, []), KEYWORDS_KEY, use_defaults)
    packaged = len(packaged_keywords().keywords) if use_defaults else 0
    return KeywordSet(tuple(k if i >= packaged else replace(k, source=KeywordSource.PACKAGED)
                            for i, k in enumerate(found.keywords)), use_defaults)  # fmt: skip


@cache
def packaged_keywords() -> KeywordSet:
    """Return the packaged keywords ISP, WAN, and UPLINK (Appendix E.15).

    Args:
        None

    Returns:
        KeywordSet: The catalog's default keyword list.

    Raises:
        PolicyError: If the packaged catalog's keywords are invalid (a bug).
    """
    option = project.catalog().option(KEYWORDS_KEY)
    found = parse_keywords(option.default if option else [], f"packaged {KEYWORDS_KEY}")
    return KeywordSet(tuple(replace(k, source=KeywordSource.PACKAGED) for k in found.keywords))
