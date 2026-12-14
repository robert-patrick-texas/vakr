"""One form in which the names of interfaces are compared (META-024, blueprint E.43 #24).

A person types ``Gi0/0/1`` where the device reports ``GigabitEthernet0/0/1``.
Both are one port, so files, imports, claims, commands and bundles compare
names in the form that ``interface_key`` gives. The stored name stays as the
device reports it. Discovery doesn't use this rule: it compares the names that
the device itself reported, each time in the same words (8.10).

The table of short forms is shared with hirdir and sunstone. It is a copy, word
for word, of ``contract/netops/contract/interface-names.json``.

Dependencies:
    importlib.resources, json: The packaged ``defaults/interface-names.json``.

Safety:
    Pure, after one packaged file is read at import.

Example:
    >>> interface_key("Gi0/0/1"), interface_key(" GigabitEthernet 0/0/1")
    ('gigabitethernet0/0/1', 'gigabitethernet0/0/1')
"""

import json
import re
from collections.abc import Callable, Iterable
from importlib.resources import files

TABLE_FILE = "interface-names.json"
"""The shared table and its test vectors, in ``vakr.defaults``."""

PROPOSED = frozenset(
    {"et", "portchannel", "fortygige", "twentyfivegigabitethernet", "hundredgigabitethernet"}
)
"""Forms that the table marks as proposed, in words that only a person can read. Nobody has
seen them on a real device yet, so a name that has one is compared as it is written (E.43)."""

_TYPE = re.compile(r"^[^0-9]+")


def _types() -> dict[str, str]:
    """Read the table of short forms and aliases.

    Args:
        None

    Returns:
        dict[str, str]: Each form, with its type written out.

    Raises:
        None
    """
    table = json.loads(files("vakr.defaults").joinpath(TABLE_FILE).read_text("utf-8"))
    return {
        form: entry["canonical"]
        for entry in table["types"]
        for form in (*entry["short"], *entry["aliases"])
        if form not in PROPOSED
    }


_TYPES = _types()


def interface_key(name: str) -> str:
    """Return the form in which an interface's name is compared.

    White space goes, capitals become small letters, and a short form of the
    type is written out. A type that the table lacks stays: none is guessed.

    Args:
        name: The name as typed, or as the device reports it.

    Returns:
        str: Such as ``gigabitethernet0/0/1``; empty when the name is blank.

    Raises:
        None
    """
    plain = "".join(name.split()).lower()
    return _TYPE.sub(lambda kind: _TYPES.get(kind[0], kind[0]), plain)


def same_interface[T](items: Iterable[T], name: str, name_of: Callable[[T], str]) -> list[T]:
    """Find what a name means among the interfaces of one device.

    An exact name wins, so two ports whose names compare alike can still be told
    apart. A blank name means none, not the ports that have no name.

    Args:
        items: The candidates, such as a device's interfaces.
        name: The name as typed.
        name_of: Gives a candidate's name.

    Returns:
        list[T]: The candidates with exactly that name, else those that compare alike.

    Raises:
        None
    """
    listed, key = list(items), interface_key(name)
    if not key:
        return []
    exact = [item for item in listed if name_of(item) == name]
    return exact or [item for item in listed if interface_key(name_of(item)) == key]
