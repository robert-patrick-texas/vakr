"""One matcher for every keyword source: word, contains and pattern (META-012, E.15, E.48).

Dependencies:
    pytest; vakr.policy.keywords, classify; tests.contract keyword samples.

Example:
    $ uv run pytest tests/unit/policy/test_keyword_match.py
"""

from dataclasses import replace

import pytest

from tests.contract.contract_keywords import keyword
from vakr.domain.enums import InterestClass
from vakr.domain.keywords import MatchKind
from vakr.policy.classify import classify
from vakr.policy.errors import PolicyError
from vakr.policy.keywords import (
    KeywordSet,
    KeywordSource,
    packaged_keywords,
    parse_keywords,
    stored_keyword,
)

IGNORED, PRIMARY, OTHER = InterestClass.IGNORED, InterestClass.PRIMARY, InterestClass.SECONDARY


def found(description: str, *stored: object) -> tuple[str, ...]:
    """Return the texts of the stored keywords that match a description.

    Args:
        description: The description.
        *stored: Stored keywords.

    Returns:
        tuple[str, ...]: The keywords that matched, in order.

    Raises:
        None
    """
    keywords = KeywordSet().with_stored(tuple(stored))  # ty: ignore[invalid-argument-type]
    return tuple(h.keyword.text for h in classify(description, keywords).hits)


def test_meta012_word_contains_and_pattern_each_match_their_way() -> None:
    """E.48: a word is a whole token; contains is anywhere; a pattern is one whole token.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    word = keyword(1, "spare")
    contains = keyword(2, "shut", MatchKind.CONTAINS)
    pattern = keyword(3, "CKT[0-9]+", MatchKind.PATTERN)
    assert found("Gi0 spare-port", word, contains, pattern) == ("spare",)
    assert found("Gi0 sparepart", word, contains, pattern) == ()
    assert found("ADMIN-SHUTDOWN", word, contains, pattern) == ("shut",)
    assert found("ISP ckt42 east", word, contains, pattern) == ("CKT[0-9]+",)
    assert found("ISP xckt42", word, contains, pattern) == ()


def test_meta012_match_case_is_off_at_first_and_narrows_word_and_contains() -> None:
    """E.48: without Match case, case doesn't count; with it, only the same letters match.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    word, contains = keyword(1, "WAN"), keyword(2, "Shutdown", MatchKind.CONTAINS)
    assert found("wan uplink SHUTDOWN", word, contains) == ("WAN", "Shutdown")
    exact = (replace(word, match_case=True), replace(contains, match_case=True))
    assert found("wan uplink SHUTDOWN", *exact) == ()
    assert found("WAN uplink Shutdown", *exact) == ("WAN", "Shutdown")


def test_meta012_ignored_is_the_strictest_else_the_last_keyword_wins() -> None:
    """E.42, E.48: Ignored wins over every tier; else the later keyword, the database's last.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    shut = keyword(1, "shutdown", MatchKind.CONTAINS, interest=IGNORED)
    other = keyword(2, "WAN", interest=OTHER)
    keywords = packaged_keywords().with_stored((other,))
    assert classify("WAN uplink", keywords).said.interest is OTHER  # the database's wins
    assert classify("WAN uplink", packaged_keywords()).said.interest is PRIMARY
    both = packaged_keywords().with_stored((shut, other))
    said = classify("shutdown WAN uplink", both).said
    assert (said.interest, said.is_wan_circuit) == (IGNORED, True)


def test_meta012_config_keywords_keep_their_syntax_and_meaning() -> None:
    """E.15: a bare word, exact: and re: read as before; the packaged ones say so.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    entries = [{"keyword": "ISP", "tag": "isp"}, {"keyword": "exact:MPLS", "tag": "m"},
               {"keyword": "re:CKT[0-9]+", "tag": "c"}]  # fmt: skip
    parsed = parse_keywords(entries, "k")
    kinds = [(k.match, k.match_case, k.source) for k in parsed.keywords]
    assert kinds == [(MatchKind.WORD, False, KeywordSource.CONFIG),
                     (MatchKind.WORD, True, KeywordSource.CONFIG),
                     (MatchKind.PATTERN, False, KeywordSource.CONFIG)]  # fmt: skip
    assert [h.token for h in classify("isp mpls MPLS ckt7", parsed).hits] == ["isp", "MPLS", "ckt7"]
    assert {k.source for k in packaged_keywords().keywords} == {KeywordSource.PACKAGED}


@pytest.mark.parametrize(("text", "match", "where"), [
    ("two words", MatchKind.WORD, "text"), ("(a+)+$", MatchKind.PATTERN, "text"),
    ("tab\there", MatchKind.CONTAINS, "text"), ("ok", MatchKind.WORD, "tag"),
])  # fmt: skip
def test_policy005_a_stored_keyword_is_checked_and_a_bad_one_left_out(
    text: str, match: MatchKind, where: str
) -> None:
    """POLICY-005, E.48: a bad word, an unsafe pattern, a control character or tag is refused.

    Args:
        text: The keyword's text.
        match: How it matches.
        where: The field the problem names.

    Returns:
        None

    Raises:
        None
    """
    bad = keyword(1, text, match, tag="no spaces" if where == "tag" else None)
    with pytest.raises(PolicyError) as caught:
        stored_keyword(bad)
    assert caught.value.issues[0].path == where
    assert KeywordSet().with_stored((bad,)).keywords == ()  # discovery goes on without it


def test_meta012_a_changed_stored_keyword_matches_as_changed() -> None:
    """E.48: each plan reads the stored list again; a change to a keyword counts at once.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    before = keyword(1, "spare")
    after = replace(before, text="unused", match=MatchKind.CONTAINS, version=2)
    assert found("Gi0/1 spare", before) == ("spare",)
    assert found("Gi0/1 spare", after) == ()
    assert found("Gi0/1 unused port", after) == ("unused",)
    assert found("Gi0/1 spare", before) == ("spare",)  # the old record still builds its own
