"""Counts with their nouns in the API's messages (UI-011).

Dependencies:
    pytest.

Example:
    $ uv run pytest tests/unit/domain/test_plurals.py
"""

import pytest

from vakr.domain.plurals import counted


@pytest.mark.parametrize(
    ("count", "said"), [(0, "0 devices"), (1, "1 device"), (2, "2 devices"), (171, "171 devices")]
)
def test_ui011_one_thing_is_singular_and_every_other_count_plural(count: int, said: str) -> None:
    """UI-011: a message says "1 device" and "2 devices", never "device(s)".

    Args:
        count: How many.
        said: The words.

    Returns:
        None

    Raises:
        None
    """
    assert counted(count, "device") == said
