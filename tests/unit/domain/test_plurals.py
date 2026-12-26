"""Counts with their nouns in the API's messages (UI-011).

Dependencies:
    pytest; ast, for the texts of the source files.

Example:
    $ uv run pytest tests/unit/domain/test_plurals.py
"""

import ast
import re
from pathlib import Path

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


def test_e73_3_no_text_leaves_the_number_of_a_noun_to_the_reader() -> None:
    """UI-011, E.73 #3: no output, log line or audit entry says "device(s)".

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    open_end = re.compile(r"[a-z]\((?:s|es|ies)\)")
    found = []
    for path in sorted((Path(__file__).parents[3] / "src").rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        if not open_end.search(text):  # few files have it, such as in ``len(s)``
            continue
        texts = [n.value for n in ast.walk(ast.parse(text)) if isinstance(n, ast.Constant)]
        found += [
            (path.name, said)
            for said in texts
            if isinstance(said, str) and open_end.search(said.replace("http(s)", ""))
        ]
    assert found == []
