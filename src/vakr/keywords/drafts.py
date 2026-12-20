"""What an admin types for a keyword, its checks, and the try box (META-012, E.48).

A draft becomes a stored record only after ``vakr.policy.keywords`` accepts
it: a word is one word of letters and digits, no control character, a
pattern passes the ``re:`` safety checks, and a tag has the tag shape. A
character that can't be seen is refused, as in every name a person types.

Dependencies:
    vakr.domain: The stored keyword and the hidden-character check.
    vakr.policy.keywords: The matcher and its checks.

Safety:
    Pure apart from one warning when the configuration's keywords are invalid;
    the warning names no keyword.

Example:
    >>> KeywordDraft("shutdown", MatchKind.CONTAINS).match_case
    False
"""

import logging
from dataclasses import dataclass, replace
from datetime import UTC, datetime

from vakr.config.loader import EffectiveConfig
from vakr.domain.enums import InterestClass
from vakr.domain.errors import ValidationError
from vakr.domain.hidden import hidden_problem
from vakr.domain.ids import KeywordId, new_id
from vakr.domain.keywords import MatchKind, StoredKeyword
from vakr.policy.classify import classify
from vakr.policy.errors import PolicyError
from vakr.policy.keywords import Keyword, KeywordSet, keywords_from_config, packaged_keywords
from vakr.policy.keywords import stored_keyword as checked

_LOG = logging.getLogger(__name__)
_TRIED_AT = datetime(2000, 1, 1, tzinfo=UTC)
"""A try stores nothing, so its record's times are a fixed one."""


@dataclass(frozen=True, slots=True)
class KeywordDraft:
    """What an admin asks a keyword to be: everything but identity and bookkeeping.

    Attributes:
        text: The word, the text, or the pattern without ``re:``.
        match: Word, contains or pattern.
        match_case: Letters must match in case (word and contains).
        interest: Primary, Other or Ignored, or ``None``.
        tag: The tag it adds, or ``None``.
        wan_circuit: It puts the interface on the WAN page.
        sticky: It makes the interface sticky.
    """

    text: str
    match: MatchKind
    match_case: bool = False
    interest: InterestClass | None = None
    tag: str | None = None
    wan_circuit: bool = False
    sticky: bool = False


def configured(config: EffectiveConfig) -> KeywordSet:
    """Return the configuration files' keywords, else the packaged ones (E.15).

    An invalid keyword stops the collector, which says why; the API keeps going.

    Args:
        config: The effective configuration.

    Returns:
        KeywordSet: The packaged and the files' keywords.

    Raises:
        None
    """
    try:
        return keywords_from_config(config)
    except PolicyError:
        _LOG.warning("a configured keyword is not valid; vakr config validate says which",
                     extra={"event_id": "keywords.config_invalid"})  # fmt: skip
        return packaged_keywords()


def build(draft: KeywordDraft, base: StoredKeyword) -> tuple[StoredKeyword, Keyword]:
    """Check a draft and build the stored record and its matcher.

    Args:
        draft: What the admin asked for.
        base: The record whose identity and times it keeps.

    Returns:
        tuple[StoredKeyword, Keyword]: The record and the matcher.

    Raises:
        ValidationError: Naming the field and the reason (422).
    """
    for name, text in (("text", draft.text), ("tag", draft.tag)):
        if text is not None and (why := hidden_problem(text)):
            raise ValidationError(f"{name} {why}", field=name)
    record = replace(base, text=draft.text, match=draft.match, match_case=draft.match_case,
                     interest=draft.interest, tag=draft.tag, wan_circuit=draft.wan_circuit,
                     sticky=draft.sticky)  # fmt: skip
    try:
        return record, checked(record)
    except PolicyError as exc:
        issue = exc.issues[0]
        raise ValidationError(f"{issue.path} {issue.reason}", field=issue.path) from None


def blank(draft: KeywordDraft, now: datetime) -> StoredKeyword:
    """Return a new record for ``build`` to fill; the WAN flag only passes its checks.

    Args:
        draft: The keyword as typed.
        now: Its times (UTC).

    Returns:
        StoredKeyword: A new ID and the time; ``build`` sets every other field.

    Raises:
        ValidationError: If the draft's text is empty or too long.
    """
    return StoredKeyword(new_id(KeywordId), draft.text, draft.match, False, None, None,
                         True, False, now, now)  # fmt: skip


def try_text(draft: KeywordDraft, description: str) -> str | None:
    """Tell what a keyword would match in a description; it reads and stores nothing (E.48 #27).

    Args:
        draft: The keyword as typed.
        description: A description to try, at most ``MAX_INPUT_LENGTH`` characters.

    Returns:
        str | None: The token or text it matched, or ``None``.

    Raises:
        ValidationError: A bad field (422).
    """
    if draft.interest is None and draft.tag is None:
        draft = replace(draft, wan_circuit=True)  # the try box needs no effect to match
    _, keyword = build(draft, blank(draft, _TRIED_AT))
    hits = classify(description, KeywordSet((keyword,))).hits
    return hits[0].token if hits else None
