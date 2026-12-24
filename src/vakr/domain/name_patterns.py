"""Name patterns that a person types, matched in a bounded number of steps (ADR-041, E.61 #8).

A pattern chooses devices by their names: ``*-rtr-*`` is every name with ``-rtr-`` in it.
``*`` stands for any run of characters, none included, and ``?`` for exactly one. Every
other character stands for itself, without regard to case, and there is no way to write
anything else. The pattern matches the whole name.

A pattern never becomes a regular expression, because some of those take a time that
doubles with each character. Here one whole number holds every place that the match can
have reached. Each character of the name moves it once, so a name of n characters
takes n steps, whatever the pattern says.

Dependencies:
    re: Cuts a pattern at its two signs; no pattern is ever compiled.
    vakr.domain.errors, hidden: The refusal, and one stored form for names.

Safety:
    Pure. The work is bounded by the length of the name (SEC-019).

Example:
    >>> routers = NamePattern("*-RTR-0?")
    >>> routers.matches("mesa-rtr-01"), routers.matches("mesa-rtr-011")
    (True, False)
"""

import re

from vakr.domain.errors import ValidationError
from vakr.domain.hidden import require_typed_name, same_form

MAX_PATTERN_LENGTH = 64
"""Characters of one pattern (Appendix E.61)."""


def _fold(text: str) -> str:
    """Return text as patterns compare it: one Unicode form, without regard to case.

    Args:
        text: A pattern or a name.

    Returns:
        str: The folded text.

    Raises:
        None
    """
    return same_form(same_form(text).casefold())


def require_pattern(text: object, field: str) -> str:
    """Return a pattern as vakr stores it, or refuse it.

    Args:
        text: The pattern as typed.
        field: The field, for the message.

    Returns:
        str: The pattern in NFC form.

    Raises:
        ValidationError: If it is not text, is empty or longer than
            ``MAX_PATTERN_LENGTH``, or has a character that can't be seen.
    """
    if not isinstance(text, str) or not text.strip() or text != text.strip():
        raise ValidationError(f"{field} must be a pattern without spaces around it", field=field)
    if len(same_form(text)) > MAX_PATTERN_LENGTH:
        raise ValidationError(f"{field} must be at most {MAX_PATTERN_LENGTH} characters",
                              field=field)  # fmt: skip
    return require_typed_name(text, field)


class NamePattern:
    """One pattern, ready to match many names."""

    __slots__ = ("_any", "_chars", "_end", "_part", "_star", "_start")

    def __init__(self, text: str) -> None:
        """Turn a pattern into the masks that a match needs.

        Bit i of a mask speaks of place i of the pattern. Two ``*`` side by side mean
        what one does, so they become one, and one shift passes any ``*``.

        Args:
            text: The pattern.

        Returns:
            None

        Raises:
            None
        """
        places: list[str] = []
        for char in _fold(text):
            if char != "*" or places[-1:] != ["*"]:
                places.append(char)
        # the longest plain part: a name without it can't match, and Python finds it fast
        self._part = max(re.split(r"[*?]", "".join(places)), key=len)
        self._star = sum(1 << i for i, c in enumerate(places) if c == "*")
        self._any = sum(1 << i for i, c in enumerate(places) if c == "?")
        self._chars: dict[str, int] = {}
        for i, char in enumerate(places):
            if char not in "*?":
                self._chars[char] = self._chars.get(char, self._any) | 1 << i
        self._start = 1 | (1 & self._star) << 1
        self._end = 1 << len(places)

    def matches(self, name: str) -> bool:
        """Tell whether the pattern matches a whole name.

        Args:
            name: The name.

        Returns:
            bool: True when it does.

        Raises:
            None
        """
        folded, at = _fold(name), self._start
        if self._part not in folded:
            return False
        for char in folded:
            at = (at & self._chars.get(char, self._any)) << 1 | at & self._star
            at |= (at & self._star) << 1
            if not at:
                return False
        return bool(at & self._end)
