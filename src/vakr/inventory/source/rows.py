"""Read the JSON objects of a bundle, each with the place where it stands (META-017, E.43).

A ``Row`` is one object of the bundle, such as ``devices[3]``. Each read checks
one field against the shared format and refuses the bundle at the first one
that breaks it: a bundle is taken whole or not at all. A field that vakr
doesn't know is no error. Its name is noted.

Dependencies:
    re: Takes the indexes out of a place, and finds half characters.

Safety:
    Pure. A message gives the place and the reason, never a value: the bytes
    may not be a bundle at all. Names that vakr doesn't know are cut and made
    printable, so they are safe in a log and on a terminal.

Example:
    >>> row = Row({"name": "exa-rtr-01", "platform": "x"}, "devices[0]", Seen())
    >>> row.required("name", 200)
    'exa-rtr-01'
    >>> row.required("id", 200)
    Traceback (most recent call last):
    vakr.inventory.source.rows.BundleError: devices[0].id: is missing or empty
"""

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field

MAX_UNKNOWN = 20
"""Names of unknown fields that are kept (E.43 #3)."""
MAX_SHOWN = 64
"""Characters kept of an unknown name or word (E.43 #3)."""

_INDEX = re.compile(r"\[[0-9]+\]")
_HALF = re.compile("[\ud800-\udfff]")  # JSON can write half of a character; UTF-8 can't


class BundleError(ValueError):
    """The bundle is refused whole; the message says where and why.

    Attributes:
        place: Such as ``devices[3].site_id``; empty for the bundle itself.
        reason: What is wrong there.
    """

    def __init__(self, place: str, reason: str) -> None:
        """Record where and why.

        Args:
            place: The place in the bundle.
            reason: What is wrong there.

        Returns:
            None

        Raises:
            None
        """
        self.place, self.reason = place, reason
        super().__init__(f"{place}: {reason}" if place else reason)


@dataclass(slots=True)
class Seen:
    """What one reading of a bundle gathers on the way.

    Attributes:
        ids: The keys of the records that the bundle holds, by the name of their list.
        whole: Whether every record that is named must be there, as in a full bundle.
        unknown: Names of unknown fields, in the order found.
    """

    ids: dict[str, frozenset[str]] = field(default_factory=dict)
    whole: bool = True
    unknown: dict[str, None] = field(default_factory=dict)


def harmless(text: str) -> str:
    """Cut a name or a word that vakr doesn't know, and make it printable.

    Args:
        text: The text as the bundle has it.

    Returns:
        str: At most ``MAX_SHOWN`` characters; ``?`` stands for a control or
        formatting character.

    Raises:
        None
    """
    return "".join(c if c.isprintable() else "?" for c in text[:MAX_SHOWN])


class Row:
    """One JSON object of a bundle, read field by field.

    Attributes:
        at: Its place, such as ``devices[3]``; empty for the bundle itself.
        seen: What this reading gathers.
    """

    __slots__ = ("_data", "at", "seen")

    def __init__(self, value: object, at: str, seen: Seen) -> None:
        """Take one value of the bundle, which must be an object.

        Args:
            value: The value.
            at: Its place.
            seen: What this reading gathers.

        Returns:
            None

        Raises:
            BundleError: If it is not an object.
        """
        if not isinstance(value, dict):
            raise BundleError(at, "must be a JSON object")
        self._data: Mapping[str, object] = value
        self.at, self.seen = at, seen

    def place(self, name: str) -> str:
        """Give the place of a field.

        Args:
            name: The field.

        Returns:
            str: Such as ``devices[3].site_id``.

        Raises:
            None
        """
        return f"{self.at}.{name}" if self.at else name

    def error(self, name: str, reason: str) -> BundleError:
        """Build the refusal for one field.

        Args:
            name: The field.
            reason: What is wrong with it.

        Returns:
            BundleError: To be raised.

        Raises:
            None
        """
        return BundleError(self.place(name), reason)

    def given(self, names: frozenset[str]) -> frozenset[str]:
        """Tell which of some fields the bundle gives, with a value or as ``null``.

        Args:
            names: The fields asked about.

        Returns:
            frozenset[str]: Those that are there (E.43 #4).

        Raises:
            None
        """
        return names.intersection(self._data)

    def note_unknown(self, known: frozenset[str]) -> None:
        """Note the names of fields that the format doesn't have (E.43 #3).

        A name that starts with ``x_`` is a producer's own, which the format allows.

        Args:
            known: The fields that the format has here.

        Returns:
            None

        Raises:
            None
        """
        unknown = self.seen.unknown
        for name in self._data:
            if name not in known and not name.startswith("x_") and len(unknown) < MAX_UNKNOWN:
                unknown[harmless(_INDEX.sub("", self.at) + "." * bool(self.at) + name)] = None

    def value(self, name: str) -> object:
        """Return a field as JSON has it.

        Args:
            name: The field.

        Returns:
            object: The value; ``None`` when it is ``null`` or left out.

        Raises:
            None
        """
        return self._data.get(name)

    def text(self, name: str, limit: int, *, null: bool = True, empty: bool = True) -> str | None:
        """Read text that may be left out.

        Args:
            name: The field.
            limit: Longest text, in characters.
            null: Whether the format takes ``null`` here.
            empty: Whether the format takes empty text here, which vakr reads as ``null``.

        Returns:
            str | None: The text; ``None`` when it is left out, ``null`` or empty.

        Raises:
            BundleError: If it is anything else, is longer, or can't be written down.
        """
        value = self._data.get(name)
        if value is None and (null or name not in self._data):
            return None
        if not isinstance(value, str):
            raise self.error(name, "must be text")
        if len(value) > limit:
            raise self.error(name, f"is longer than {limit} characters")
        if _HALF.search(value):
            raise self.error(name, "holds half of a character")
        if not (value or empty):
            raise self.error(name, "must not be empty")
        return value or None

    def required(self, name: str, limit: int) -> str:
        """Read text that must be there.

        Args:
            name: The field.
            limit: Longest text, in characters.

        Returns:
            str: The text.

        Raises:
            BundleError: If it is missing, empty, longer, or not text.
        """
        value = self.text(name, limit)
        if value is None:
            raise self.error(name, "is missing or empty")
        return value

    def items(self, name: str) -> list[object]:
        """Read a list.

        Args:
            name: The field.

        Returns:
            list[object]: Its items; empty when the list is left out.

        Raises:
            BundleError: If it is not a list.
        """
        value = self._data.get(name, [])
        if not isinstance(value, list):
            raise self.error(name, "must be a list")
        return value

    def rows(self, name: str) -> Iterator[Row]:
        """Read a list of objects, one at a time, so that a bad one ends the reading there.

        Args:
            name: The field.

        Returns:
            Iterator[Row]: The objects, in order; none when the list is left out.

        Raises:
            BundleError: If it is not a list, or at the first item that is not an object.
        """
        at = self.place(name)
        return (Row(one, f"{at}[{i}]", self.seen) for i, one in enumerate(self.items(name)))

    def child(self, name: str) -> Row | None:
        """Read an object inside this one.

        Args:
            name: The field.

        Returns:
            Row | None: The object, or ``None`` when it is left out or ``null``.

        Raises:
            BundleError: If it is not an object.
        """
        value = self._data.get(name)
        return None if value is None else Row(value, self.place(name), self.seen)
