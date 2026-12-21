"""Names as a person types them: one stored form, and no character that misleads (E.41 #19, E.49).

A network team tells sites, devices and circuits apart by their names. A character that
shows nothing, such as U+200B, makes two different names look the same, and a
text-direction character such as U+202E shows a name in another order than the stored
one. So does a space other than U+0020, such as the no-break space U+00A0, and so does
the same letter written in two Unicode forms (``ü`` as one code point, or as ``u`` and a
combining mark). So a reader could act on the wrong device. Every way in for a typed
name uses ``typed_name``: `inventory.toml` and imports, the API and the web UI, account
display names, and dashboard names and titles. It gives the name in NFC form and refuses
both kinds of character. Records don't check it, so a stored name still loads.

Dependencies:
    unicodedata: The category of each character, and NFC.
    vakr.domain.errors: The refusal of ``require_typed_name``.

Safety:
    Pure. The reason names a character by its code, never shows it.

Example:
    >>> hidden_problem("dal1") is None
    True
    >>> hidden_problem("dal" + chr(0x200B) + "1")
    "must not contain U+200B, a character that can't be seen"
    >>> typed_name("edge" + chr(0xA0) + "1")[1]
    'must not contain U+00A0 (no-break space): use a plain space'
    >>> typed_name("Zu" + chr(0x308) + "rich") == ("Z" + chr(0xFC) + "rich", None)
    True
"""

import unicodedata

from vakr.domain.errors import ValidationError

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


def same_form(text: str) -> str:
    """Return a name in the one form that vakr compares names in: NFC (E.49 #31).

    A name stored before E.49, or from hirdir, may be in another form; comparing
    both sides in NFC finds it by the name a file gives.

    Args:
        text: A name.

    Returns:
        str: The name in NFC form.

    Raises:
        None
    """
    return unicodedata.normalize("NFC", text)


def typed_length(text: str) -> int:
    """Count a typed name's characters as vakr keeps it: in NFC form (E.49 #30, E.50).

    The API bounds a name with it, so a name typed in NFD near its bound is counted as
    ``typed_name`` stores it, not as sent.

    Args:
        text: The name as typed.

    Returns:
        int: Its length in NFC form.

    Raises:
        None
    """
    return len(same_form(text))


def typed_name(text: str) -> tuple[str, str | None]:
    """Return a typed name in NFC form, and why it is refused, if it is (E.41 #19, E.49 #29, #30).

    NFC gives one name one stored form, so a check of its length or of a name already taken
    sees ``Zürich`` typed either way as one name. A space other than U+0020 (Unicode
    category Zs) looks like a plain space, so it is refused too.

    Args:
        text: The name as typed, trimmed. A stored name that an edit keeps is not passed.

    Returns:
        tuple[str, str | None]: The name in NFC form, and the reason, or ``None``.

    Raises:
        None
    """
    name = same_form(text)  # the reason names a character as typed
    if why := hidden_problem(text):
        return name, why
    for char in text:
        if char != " " and unicodedata.category(char) == "Zs":
            kind = unicodedata.name(char, "space").lower()
            return name, f"must not contain U+{ord(char):04X} ({kind}): use a plain space"
    return name, None


def require_typed_name(text: str, field: str) -> str:
    """Return a typed name in NFC form, or refuse it, naming the field (E.41 #19, E.49 #29).

    Args:
        text: The name as typed, trimmed.
        field: The field, for the message, such as ``display_name``.

    Returns:
        str: The name in NFC form.

    Raises:
        ValidationError: If ``typed_name`` refuses it.
    """
    name, why = typed_name(text)
    if why:
        raise ValidationError(f"{field} {why}", field=field)
    return name
