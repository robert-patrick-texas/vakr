"""Bundles for the tests of the inventory source: the shared examples, and one of vakr's own.

``full-replacement.json`` is a full bundle for vakr, as hirdir writes one. The
shared format's own example of a replacement is of mode ``changes``, which a
pull refuses. In this one a router took the place of another, a second router
was taken away from vakr, a stack is new, and a circuit has unequal rates. It
passes the shared format's strict check. Addresses are RFC 5737 documentation
addresses, and names use ``example.net``.

Dependencies:
    json, pathlib: Reading the files.

Example:
    >>> replacement()["mode"], dotted(replacement(), "devices.0.name")
    ('full', 'exa-wan-01')
"""

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
CONTRACT = ROOT / "contract/netops/contract"
EXAMPLES = CONTRACT / "examples"
REPLACEMENT = ROOT / "tests/fixtures/netops/full-replacement.json"
CATALOG = EXAMPLES / "valid" / "12-hirdir-catalog.json"
"""The contract's example of a bundle with a catalog (contract 1.2.0, E.47)."""

OLD, NEW, GONE, STACK = (f"0193a8e2-6c1f-7a10-8b2c-3d4e5f00{n}" for n in (1001, 1003, 1002, 1010))
"""Devices of the bundle: the router that was replaced, what came, the one removed, the stack."""


def replacement() -> dict[str, Any]:
    """Return the bundle as JSON objects, to be changed and read.

    Args:
        None

    Returns:
        dict[str, Any]: A copy of its own for each caller.

    Raises:
        None
    """
    return json.loads(REPLACEMENT.read_text("utf-8"))


def raw(bundle: object) -> bytes:
    """Write a bundle as a producer sends it.

    Args:
        bundle: The JSON value.

    Returns:
        bytes: Its text in UTF-8.

    Raises:
        None
    """
    return json.dumps(bundle, ensure_ascii=False).encode()


def dotted(bundle: Any, path: str) -> Any:
    """Return one value of a bundle.

    Args:
        bundle: The JSON value.
        path: The way to it, such as ``devices.0.name``.

    Returns:
        Any: The value.

    Raises:
        KeyError: If there is no such field.
    """
    for step in path.split("."):
        bundle = bundle[int(step) if step.isdigit() else step]
    return bundle


def changed(path: str, value: object) -> bytes:
    """Write the bundle with one value changed or added.

    Args:
        path: The way to the value, such as ``devices.0.site_id``.
        value: The new value.

    Returns:
        bytes: The bundle's text.

    Raises:
        KeyError: If the way to it doesn't exist.
    """
    bundle = replacement()
    above, _, name = path.rpartition(".")
    holder: Any = dotted(bundle, above) if above else bundle
    holder[int(name) if name.isdigit() else name] = value
    return raw(bundle)
