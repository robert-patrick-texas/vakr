"""The message that refuses an old key and names the new one (ADR-037, E.41 decision 1).

Dependencies:
    pytest; vakr.domain.renamed_keys.

Example:
    $ uv run pytest tests/unit/domain/test_renamed_keys.py
"""

import pytest

from vakr.domain.renamed_keys import unknown


@pytest.mark.parametrize(
    ("key", "allowed", "expected"),
    [
        ("timezone", {"name", "time_zone"}, "unknown column; it is now time_zone"),
        ("provider", {"name", "site"}, "unknown column; expected one of: name, site"),
        ("colour", {"b", "a"}, "unknown column; expected one of: a, b"),
    ],
)
def test_a_renamed_key_is_named_only_where_its_new_name_fits(
    key: str, allowed: set[str], expected: str
) -> None:
    """E.41 decision 1: the hint is given only by a table that takes the new name.

    Args:
        key: The refused key.
        allowed: Keys of the table.
        expected: The message.

    Returns:
        None

    Raises:
        None
    """
    assert unknown(key, allowed, "column") == expected
