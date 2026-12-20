"""Names refuse characters that can't be seen, and look-alike spaces, and are kept in NFC.

META-006, SEC-005, Appendix E.41 decision 19 and E.49 #29 and #30. A hidden character or a
space other than U+0020 makes two different names look the same, or shows a name in another
order than the stored one, and so does one letter in two Unicode forms. This checks the
functions that every way in uses.

Dependencies:
    pytest; vakr.domain.hidden.

Example:
    $ uv run pytest tests/unit/domain/test_hidden_names.py
"""

import unicodedata

import pytest

from vakr.domain.errors import ValidationError
from vakr.domain.hidden import hidden_problem, require_typed_name, typed_name

_HIDDEN = (
    0x0001, 0x0085, 0x009B, 0x00AD, 0x034F, 0x061C, 0x115F, 0x1160, 0x17B4, 0x17B5, 0x180B,
    0x180E, 0x200B, 0x200C, 0x200D, 0x200E, 0x202E, 0x2028, 0x2029, 0x2060, 0x2066, 0x2800,
    0x3164, 0xD800, 0xFE00, 0xFE0F, 0xFEFF, 0xFFA0, 0xFFF0, 0x1BCA0, 0x1D159, 0x1D173,
    0xE0041, 0xE0100,
)  # fmt: skip
"""One of each kind: controls, format characters, separators, a surrogate, Unicode's
default-ignorable code points (variation selectors, tags, fillers), and blanks."""

_LOOK_ALIKE = (
    0x00A0, 0x1680, 0x2000, 0x2001, 0x2002, 0x2003, 0x2004, 0x2005, 0x2006, 0x2007, 0x2008,
    0x2009, 0x200A, 0x202F, 0x205F, 0x3000,
)  # fmt: skip
"""Every space of Unicode category Zs but U+0020: 16 of the 17."""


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
    assert typed_name(name) == (name, None)


@pytest.mark.parametrize("code", _LOOK_ALIKE, ids=lambda code: f"U+{code:04X}")
def test_e49_29_a_space_other_than_u0020_is_refused(code: int) -> None:
    """E.49 #29, META-006: the refusal names the space by its code and its Unicode name.

    Args:
        code: The space's code point.

    Returns:
        None

    Raises:
        None
    """
    space = chr(code)
    assert unicodedata.category(space) == "Zs"
    kind = unicodedata.name(space).lower()
    why = typed_name(f"edge{space}1")[1]  # U+2000 and U+2001 are U+2002 and U+2003 in NFC
    assert why == f"must not contain U+{code:04X} ({kind}): use a plain space"


def test_e49_30_a_typed_name_is_kept_in_nfc() -> None:
    """E.49 #30, META-006: a name typed in NFD is the same name as in NFC.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    name = "Zürich Süd"
    decomposed = unicodedata.normalize("NFD", name)
    assert (decomposed != name, len(decomposed), len(name)) == (True, 12, 10)
    assert typed_name(decomposed) == typed_name(name) == (name, None)
    assert typed_name(f"dal{chr(0x200B)}1")[1] == (
        "must not contain U+200B, a character that can't be seen")  # fmt: skip


def test_e49_29_require_typed_name_names_the_field() -> None:
    """E.49 #29, SEC-005: the refusal names the field and the code, never the text.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert require_typed_name(unicodedata.normalize("NFD", "Köln"), "name") == "Köln"
    with pytest.raises(ValidationError) as caught:
        require_typed_name(f"Bob{chr(0x3000)}Admin", "display_name")
    assert str(caught.value).startswith("display_name must not contain U+3000 (ideographic space)")
    assert "Bob" not in str(caught.value)
