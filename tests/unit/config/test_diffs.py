"""The diff ``vakr config upgrade`` prints: the standard one, and quick for a long file (CFGM-002).

Dependencies:
    difflib: The reference output.

Example:
    $ uv run pytest tests/unit/config/test_diffs.py
"""

import difflib

import pytest

from vakr.lifecycle.configmerge import diffs


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("", "a\n"),
        ("a\n", ""),
        ("a\nb", "a\nc"),
        ("".join(f"{i}\n" for i in range(40)), "".join(f"{i}\n" for i in range(40) if i != 20)),
        ("same\n", "same\n"),
    ],
)
def test_a_short_file_has_the_standard_diff(before: str, after: str) -> None:
    """CFGM-002: hunks, headers, and context are those of ``difflib.unified_diff``.

    Args:
        before: Old text.
        after: New text.

    Returns:
        None

    Raises:
        None
    """
    lines = difflib.unified_diff(
        before.splitlines(keepends=True), after.splitlines(keepends=True), "x (before)", "x (after)"
    )
    expected = "".join(line if line.endswith("\n") else f"{line}\n" for line in lines)
    assert diffs.unified_diff(before, after, "x") == expected


def test_a_long_file_shows_each_change_once() -> None:
    """CFGM-002, E.26: across windows, only the changed lines are shown, at their line numbers.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    entries = range(3 * diffs.WINDOW)
    before = "".join(f"[[x]]\nname = {i}\nold = {i}\n" for i in entries)
    after = "config_version = 2\n" + before.replace("old", "new")
    lines = diffs.unified_diff(before, after, "x").splitlines()[2:]
    assert [x for x in lines if x[0] == "-"] == [f"-old = {i}" for i in entries]
    added = [x for x in lines if x[0] == "+"]
    assert added == ["+config_version = 2", *(f"+new = {i}" for i in entries)]
    assert [x for x in lines if x[0] == "@"] == [
        f"@@ -1,{3 * len(entries)} +1,{3 * len(entries) + 1} @@"
    ]
