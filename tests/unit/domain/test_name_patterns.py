"""Name patterns: what they match, and the steps that a match takes (ADR-041, E.61 #8, SEC-019).

Dependencies:
    pytest; vakr.domain.name_patterns.

Example:
    $ uv run pytest tests/unit/domain/test_name_patterns.py
"""

import fnmatch
import random
import time

import pytest

from vakr.domain.errors import ValidationError
from vakr.domain.name_patterns import MAX_PATTERN_LENGTH, NamePattern, require_pattern


@pytest.mark.parametrize(
    ("pattern", "name", "found"),
    [
        ("*-rtr-*", "mesa-rtr-01", True),
        ("*-rtr-*", "mesa-sw-01", False),
        ("mesa-*", "MESA-core-01", True),
        ("mesa", "mesa-core-01", False),  # the whole name, not a part of it
        ("mesa-sw-0?", "mesa-sw-01", True),
        ("mesa-sw-0?", "mesa-sw-0", False),
        ("*", "anything", True),
        ("**??", "ab", True),
        ("**??", "a", False),
        ("a.c", "abc", False),  # a dot is a dot: no regular expression
        ("[ab]*", "a1", False),
        ("(a+)+$", "aaaa", False),
        ("z\u00fcrich-*", "Zu\u0308rich-01", True),  # one name in two Unicode forms (E.49 #31)
    ],
)
def test_e61_8_a_pattern_covers_the_whole_name(pattern: str, name: str, found: bool) -> None:
    """E.61 #8: ``*`` and ``?`` alone are special, and case does not count.

    Args:
        pattern: The pattern.
        name: A device's name.
        found: Whether it matches.

    Returns:
        None

    Raises:
        None
    """
    assert NamePattern(pattern).matches(name) is found


def test_e61_8_patterns_agree_with_the_shell_on_random_names() -> None:
    """E.61 #8: on names of plain letters the answer is the shell's.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    pick = random.Random(61)  # noqa: S311  # test data, not a secret
    for _ in range(20_000):
        pattern = "".join(pick.choice("ab*?") for _ in range(pick.randint(1, 8)))
        name = "".join(pick.choice("ab") for _ in range(pick.randint(1, 9)))
        found = NamePattern(pattern).matches(name)
        assert found == fnmatch.fnmatchcase(name, pattern), (pattern, name)


def test_sec019_a_pattern_made_to_run_away_is_answered_at_once() -> None:
    """SEC-019, E.61 #8: a match takes one step for each character of the name.

    A backtracking engine never finishes this one. The bound here is loose, so that a busy
    host does not fail it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    worst = NamePattern(("*a" * MAX_PATTERN_LENGTH)[: MAX_PATTERN_LENGTH - 1] + "b")
    began = time.process_time()
    assert not any(worst.matches("a" * 253) for _ in range(200))
    assert time.process_time() - began < 2.0


@pytest.mark.parametrize(
    "text", ["", " ", " a*", "a* ", "x" * (MAX_PATTERN_LENGTH + 1), "a\u200b*", "a\u00a0*", 7, None]
)
def test_e61_8_a_pattern_is_refused_before_it_is_stored(text: object) -> None:
    """E.61 #8, E.41 #19: empty, padded, too long, or with a character that can't be seen.

    Args:
        text: The pattern as sent.

    Returns:
        None

    Raises:
        None
    """
    with pytest.raises(ValidationError) as caught:
        require_pattern(text, "widgets[0].devices[0].text")
    assert caught.value.field == "widgets[0].devices[0].text"
