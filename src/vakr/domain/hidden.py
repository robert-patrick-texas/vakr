"""Characters that a name can't show, refused where a person types one (Appendix E.41 #19).

A network team tells sites, devices and circuits apart by their names. A character that
shows nothing, such as U+200B, makes two different names look the same, and a
text-direction character such as U+202E shows a name in another order than the stored
one. So a reader could act on the wrong device. Every way in for a typed name uses this
one check: `inventory.toml` and imports, the API and the web UI, account display names,
and dashboard names and titles. Records don't check it, so a stored name still loads.

Dependencies:
    unicodedata: The category of each character.

Safety:
    Pure. The reason names a character by its code, never shows it.

Example:
    >>> hidden_problem("dal1") is None
    True
    >>> hidden_problem("dal" + chr(0x200B) + "1")
    "must not contain U+200B, a character that can't be seen"
"""

import unicodedata

_UNSEEN = frozenset({"Cc", "Cf", "Cs", "Zl", "Zp"})
"""Unicode categories that show nothing in a name: controls, format characters such as
U+200B and U+202E, lone surrogates, and the line and paragraph separators."""

_IGNORABLE = (
    (0x00AD, 0x00AD), (0x034F, 0x034F), (0x061C, 0x061C), (0x115F, 0x1160), (0x17B4, 0x17B5),
    (0x180B, 0x180F), (0x200B, 0x200F), (0x202A, 0x202E), (0x2060, 0x206F), (0x2800, 0x2800),
    (0x3164, 0x3164), (0xFE00, 0xFE0F), (0xFEFF, 0xFEFF), (0xFFA0, 0xFFA0), (0xFFF0, 0xFFF8),
    (0x1BCA0, 0x1BCA3), (0x1D159, 0x1D159), (0x1D173, 0x1D17A), (0xE0000, 0xE0FFF),
)  # fmt: skip
"""Unicode's default-ignorable code points, which show nothing whatever their category,
and the blanks U+2800 and U+1D159. Unicode keeps the ignorable list stable."""

_SHOWS_NOTHING = frozenset(chr(code) for low, high in _IGNORABLE for code in range(low, high + 1))
"""Every character of ``_IGNORABLE``, for a lookup of one character at a time."""


def hidden_problem(text: str) -> str | None:
    """Say why a name that a person types may not hold a character that can't be seen (E.41 #19).

    Such a character makes two different names look the same, or shows a name in
    another order than the stored one, so a reader could take one name for another.

    Args:
        text: The name as typed. Records do not check it, so a stored name still loads.

    Returns:
        str | None: The reason, or ``None`` when the name has none.

    Raises:
        None
    """
    for char in text:
        if char in _SHOWS_NOTHING or unicodedata.category(char) in _UNSEEN:
            return f"must not contain U+{ord(char):04X}, a character that can't be seen"
    return None
