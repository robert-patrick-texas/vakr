"""Records of one bundle that can't all be in vakr: both wait, whatever else is so (E.43 #17).

hirdir lets two devices have one name or one address. vakr doesn't. The whole
bundle is compared before anything is worked out. So the answer doesn't hang on
the order of the bundle, or on which of the two waits for another reason too.

Dependencies:
    None.

Safety:
    Pure.

Example:
    >>> found = twins("device", [("d1", "name", "exa", "exa"), ("d2", "name", "exa", "exa")])
    >>> found["d1"]
    "another device in hirdir has the name 'exa' too (d2); change one of them there"
"""

from collections import defaultdict
from collections.abc import Hashable, Iterable

MAX_NAMED = 5
"""Keys of others that one reason names."""
_FIELDS = ("name", "code", "address")
"""Which field a reason names where two records share more than one."""

type Claim = tuple[str, str, Hashable, str]
"""A record's key in hirdir, the field, the value as vakr compares it, and as it is shown."""


def twins(kind: str, claims: Iterable[Claim]) -> dict[str, str]:
    """Find the records of one kind that share what must be unique.

    Args:
        kind: ``region``, ``site`` or ``device``.
        claims: What each record would have.

    Returns:
        dict[str, str]: Why each of them waits, by its key in hirdir. The first field counts.

    Raises:
        None
    """
    holders: defaultdict[tuple[str, Hashable], list[tuple[str, str]]] = defaultdict(list)
    for hid, field, value, shown in claims:
        holders[field, value].append((hid, shown))
    found: dict[str, str] = {}
    for (field, _), those in sorted(holders.items(), key=lambda held: _FIELDS.index(held[0][0])):
        if len(those) > 1:
            for hid, shown in those:
                why = (f"another {kind} in hirdir has the {field} {shown!r} too "
                       f"({others(hid, those)}); change one of them there")  # fmt: skip
                found.setdefault(hid, why)
    return found


def others(hid: str, those: Iterable[tuple[str, str]]) -> str:
    """Name the other ones by their keys.

    Args:
        hid: The record itself.
        those: All of them.

    Returns:
        str: At most ``MAX_NAMED`` keys.

    Raises:
        None
    """
    keys = sorted(key for key, _ in those if key != hid)
    more = f" and {len(keys) - MAX_NAMED} more" if len(keys) > MAX_NAMED else ""
    return ", ".join(keys[:MAX_NAMED]) + more
