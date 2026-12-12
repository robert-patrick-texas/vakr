"""Keys that took another name, for the message that refuses the old one (ADR-037, E.41).

vakr accepts no old names (ADR-031). A refusal that says the new name
saves the operator a search in the release notes. One table serves every
place that refuses an unknown key: TOML tables, CSV headers, and API
bodies. An operator file of an older release is not refused: the migrations
in ``config-migrations.toml`` hold the same renames (CFGM-007), and a test
compares the two.

Dependencies:
    collections.abc: Collection type.

Safety:
    Pure. Messages hold key names only, never values.

Example:
    >>> unknown("provider", {"carrier", "comment"})
    'unknown key; it is now carrier'
    >>> unknown("colour", {"carrier", "comment"})
    'unknown key; expected one of: carrier, comment'
"""

from collections.abc import Collection

RENAMED = {
    "provider": "carrier",
    "circuit_id": "carrier_circuit_id",
    "timezone": "time_zone",
    "include_provider_patterns": "include_carrier_patterns",
    "exclude_provider_patterns": "exclude_carrier_patterns",
    "include_circuit_id_patterns": "include_carrier_circuit_id_patterns",
    "exclude_circuit_id_patterns": "exclude_carrier_circuit_id_patterns",
}
"""Each old name and the name it has now; a policy rule's short form holds a field's name."""


def unknown(key: str, allowed: Collection[str], what: str = "key") -> str:
    """Say that a key is unknown, and its new name where the same table takes that one.

    Args:
        key: The key that was refused.
        allowed: Keys the table takes.
        what: What it is called there, such as ``column``.

    Returns:
        str: The reason, without the key.

    Raises:
        None
    """
    new = RENAMED.get(key)
    if new in allowed:
        return f"unknown {what}; it is now {new}"
    return f"unknown {what}; expected one of: {', '.join(sorted(allowed))}"
