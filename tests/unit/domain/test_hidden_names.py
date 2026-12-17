"""Names refuse characters that can't be seen (META-006, SEC-005, Appendix E.41 decision 19).

A hidden character makes two different names look the same, or shows a name in another
order than the stored one. This checks the one function that every way in uses.

Dependencies:
    pytest; vakr.domain.hidden.

Example:
    $ uv run pytest tests/unit/domain/test_hidden_names.py
"""

import pytest

from vakr.domain.hidden import hidden_problem

_HIDDEN = (
    0x0001, 0x0085, 0x009B, 0x00AD, 0x034F, 0x061C, 0x115F, 0x1160, 0x17B4, 0x17B5, 0x180B,
    0x180E, 0x200B, 0x200C, 0x200D, 0x200E, 0x202E, 0x2028, 0x2029, 0x2060, 0x2066, 0x2800,
    0x3164, 0xD800, 0xFE00, 0xFE0F, 0xFEFF, 0xFFA0, 0xFFF0, 0x1BCA0, 0x1D159, 0x1D173,
    0xE0041, 0xE0100,
)  # fmt: skip
"""One of each kind: controls, format characters, separators, a surrogate, Unicode's
default-ignorable code points (variation selectors, tags, fillers), and blanks."""


@pytest.mark.parametrize("code", _HIDDEN, ids=lambda code: f"U+{code:04X}")
def test_e41_19_a_character_that_cant_be_seen_is_refused(code: int) -> None:
    """E.41 #19, SEC-005: the refusal names the character by its code, never shows it.

    Args:
        code: The character's code point.

    Returns:
        None

    Raises:
        None
    """
    why = hidden_problem(f"dal{chr(code)}1")
    assert why == f"must not contain U+{code:04X}, a character that can't be seen"


@pytest.mark.parametrize(
    "name",
    [
        "dal1",
        "Zürich Süd",
        "São Paulo",
        "東京",
        "Köln-Ehrenfeld 2",
        "edge 1 🙂",
        "القاهرة",
        "תל אביב",
        "नई दिल्ली",
        "กรุงเทพ",
    ],
)
def test_e41_19_a_name_that_shows_every_character_passes(name: str) -> None:
    """E.41 #19, META-006: letters of every script, spaces and symbols stay allowed.

    Args:
        name: A name that a person can read in full.

    Returns:
        None

    Raises:
        None
    """
    assert hidden_problem(name) is None
