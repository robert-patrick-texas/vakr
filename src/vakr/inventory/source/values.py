"""Read the kinds of value that the shared format defines: keys, words, moments, rates (E.43).

Each function reads one field of a ``Row`` and refuses the bundle when the
value breaks the format.

Dependencies:
    datetime, decimal, re: Moments, exact rates, and the format's patterns.
    vakr.inventory.source.rows: The object that a field is read from.

Safety:
    Pure. Messages give the place and the reason, never the value.

Example:
    >>> from vakr.inventory.source.rows import Seen
    >>> rate(Row({"down_mbps": 0, "up_mbps": 500}, "circuits[0]", Seen()), "down_mbps") is None
    True
"""

import re
from datetime import datetime
from decimal import Decimal

from vakr.inventory.source.rows import Row, harmless

MAX_ID = 200
"""Longest key of a record, in characters (the shared format)."""

_HID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
_MOMENT = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,9})?Z")
_SYSTEM = re.compile(r"[a-z][a-z0-9-]{1,39}")
_NO_RATE = 10**18
"""No circuit comes near it. It keeps a number with a huge exponent out of the arithmetic."""


def word(row: Row, name: str) -> str | None:
    """Read a word of one of the format's lists, such as a status.

    A later version 1.x of the format may add words. So an unknown one refuses
    nothing: it is handed on, for the plan to list (E.43 #3).

    Args:
        row: The object.
        name: The field.

    Returns:
        str | None: The word, cut and printable; ``None`` when it is left out.

    Raises:
        BundleError: If it is not text, or is empty.
    """
    value = row.text(name, MAX_ID, null=False, empty=False)
    return None if value is None else harmless(value)


def system(row: Row, name: str) -> str:
    """Read the name of a system, such as ``hirdir``.

    Args:
        row: The object.
        name: The field.

    Returns:
        str: The name.

    Raises:
        BundleError: If it is missing, or not such a name.
    """
    value = row.required(name, MAX_ID)
    if not _SYSTEM.fullmatch(value):
        raise row.error(name, "is not the name of a system")
    return value


def hid(row: Row, name: str = "hid") -> str | None:
    """Read a key of hirdir.

    Args:
        row: The object.
        name: The field.

    Returns:
        str | None: The key, or ``None`` where the producer doesn't know it.

    Raises:
        BundleError: If it is not a UUID of version 7 in small letters.
    """
    value = row.text(name, MAX_ID, empty=False)
    if value is not None and not _HID.fullmatch(value):
        raise row.error(name, "is not a UUID of version 7 in small letters")
    return value


def hids(row: Row, name: str) -> tuple[str, ...]:
    """Read a list of hirdir's keys.

    Args:
        row: The object.
        name: The field.

    Returns:
        tuple[str, ...]: The keys, in order.

    Raises:
        BundleError: If it is not a list of such keys.
    """
    found = [one for one in row.items(name) if isinstance(one, str) and _HID.fullmatch(one)]
    if len(found) != len(row.items(name)):
        raise row.error(name, "must be a list of UUIDs of version 7 in small letters")
    return tuple(found)


def reference(row: Row, name: str, held_in: str) -> str | None:
    """Read the key of another record of the bundle.

    Args:
        row: The object.
        name: The field.
        held_in: The list that holds the other record, such as ``sites``.

    Returns:
        str | None: The key, or ``None`` when the object names none.

    Raises:
        BundleError: If a full bundle doesn't hold that record, or the key is empty.
    """
    value = row.text(name, MAX_ID, empty=False)
    if value is not None and row.seen.whole and value not in row.seen.ids[held_in]:
        raise row.error(name, f"names a record that is not in {held_in}")
    return value


def moment(row: Row, name: str) -> datetime:
    """Read a moment in UTC.

    Args:
        row: The object.
        name: The field.

    Returns:
        datetime: The moment, aware, to the microsecond.

    Raises:
        BundleError: If it is missing, has another offset, or is no real moment.
    """
    value = row.required(name, MAX_ID)
    try:
        if _MOMENT.fullmatch(value):
            return datetime.fromisoformat(value)
    except ValueError:
        pass  # such as 30 February: refused below, in the same words
    raise row.error(name, "is not a time in UTC that ends in Z")


def rate(row: Row, name: str) -> Decimal | None:
    """Read a rate in Mb/s.

    Args:
        row: The object.
        name: The field.

    Returns:
        Decimal | None: The rate exactly as written. ``None`` when it is left out,
        ``null``, or 0, which vakr reads as blank (E.41).

    Raises:
        BundleError: If it is no rate, or has more than two decimals.
    """
    value = row.value(name)
    if value is None:
        return None
    number = isinstance(value, int | Decimal) and not isinstance(value, bool)
    if not number or not 0 <= value < _NO_RATE:
        raise row.error(name, "is not a rate in Mb/s")
    exact = Decimal(value)
    plain = exact.normalize()  # 1.50 has one decimal
    if plain != exact or int(plain.as_tuple().exponent) < -2:
        raise row.error(name, "has more than two decimals")
    return plain or None
