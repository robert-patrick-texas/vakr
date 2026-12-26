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


@pytest.mark.parametrize(
    ("noun", "one", "two"),
    [("reply", "1 reply", "2 replies"), ("retry", "1 retry", "2 retries"),
     ("discontinuity", "1 discontinuity", "2 discontinuities"),
     ("UTC day", "1 UTC day", "2 UTC days"), ("more row", "1 more row", "2 more rows")],
)  # fmt: skip
def test_e73_3_a_noun_in_y_has_its_own_plural(noun: str, one: str, two: str) -> None:
    """UI-011, E.73 #3: "2 replies" and "2 days", never "2 replys".

    Args:
        noun: The noun.
        one: One of it.
        two: Two of it.

    Returns:
        None

    Raises:
        None
    """
    assert (counted(1, noun), counted(2, noun)) == (one, two)


NOUNS = (
    "baselines|buckets|days|devices|discontinuities|errors|files|interfaces|members|models|"
    "observations|polls|probes|problems|reads|records|reloads|replies|requests|retries|rows|"
    "samples|sessions|sites|slots|spikes|timeouts|values|vendors"
)
"""What vakr counts in these texts."""


def _fixed_plurals(tree: ast.AST) -> list[str]:
    """Find each count whose noun is a plural whatever the count is.

    Args:
        tree: A module.

    Returns:
        list[str]: The words after the number. A bound, such as ``{MAX_BATCH} devices``, is no
        count, and "3 of 5 interfaces" is right.

    Raises:
        None
    """
    after = re.compile(rf" (?:[a-z/-]+ )?(?:{NOUNS})\b")
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            found += re.findall(rf"%d (?:[a-z/-]+ )?(?:{NOUNS})\b", node.value)
        if not isinstance(node, ast.JoinedStr):
            continue
        for n, (value, text) in enumerate(zip(node.values, node.values[1:], strict=False)):
            before = node.values[n - 1] if n else None
            if not isinstance(value, ast.FormattedValue) or not isinstance(text, ast.Constant):
                continue
            exact = value.format_spec is None  # "1.0 days" is right
            bound = re.search(r"\b[A-Z][A-Z_]+\b", ast.unparse(value.value))
            share = isinstance(before, ast.Constant) and str(before.value).endswith(" of ")
            if exact and not bound and not share and (match := after.match(str(text.value))):
                found.append(f"{ast.unparse(value.value)}{match[0]}")
    return found


def test_e73_3_no_output_of_the_node_writes_one_as_many() -> None:
    """UI-011, E.73 #3: "1 interface discovered", never "1 interfaces", in output and logs.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    root = Path(__file__).parents[3] / "src/vakr"
    paths = [p for part in ("cli", "app", "health") for p in (root / part).rglob("*.py")]
    paths += (root / "query").glob("acceptance*.py")
    found = {}
    for path in paths:
        if wrong := _fixed_plurals(ast.parse(path.read_text(encoding="utf-8"))):
            found[str(path.relative_to(root))] = wrong
    assert found == {}
