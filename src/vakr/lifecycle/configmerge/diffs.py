r"""Unified diffs of operator files, in time that grows with the file's length.

An upgrade shows the operator what it changed. ``difflib`` compares whole
files, and its time grows with the square of the number of changes: a
migration that renames two keys in each of 20,000 entries took more than
four minutes to show, while a package installation waited. Migrations
change lines where they stand, so comparing the files a window at a time
finds the same changes in seconds. A file that fits in one window is
compared exactly as ``difflib.unified_diff`` does.

Dependencies:
    difflib: The comparison inside each window, and the grouping into hunks.

Safety:
    Pure functions over text.

Example:
    >>> print(unified_diff("a = 1\nb = 2\n", "a = 1\nb = 3\n", "x.toml"), end="")
    --- x.toml (before)
    +++ x.toml (after)
    @@ -1,2 +1,2 @@
     a = 1
    -b = 2
    +b = 3
"""

from collections.abc import Sequence
from difflib import Match, SequenceMatcher

WINDOW = 2_000
"""Lines of each file compared at a time."""


def _equal_runs(old: Sequence[str], new: Sequence[str]) -> list[Match]:
    """Find the runs of equal lines, each window starting where the last run ended.

    Args:
        old: Old lines.
        new: New lines.

    Returns:
        list[Match]: Runs in order, ending with the empty one ``difflib`` expects.

    Raises:
        None
    """
    runs: list[Match] = []
    i = j = 0
    while i < len(old) and j < len(new):
        left, right = old[i : i + WINDOW], new[j : j + WINDOW]
        found = SequenceMatcher(None, left, right).get_matching_blocks()[:-1]
        for start, other, size in found:
            last = runs[-1] if runs else Match(0, 0, 0)
            if (last.a + last.size, last.b + last.size) == (i + start, j + other):
                runs[-1:] = [Match(last.a, last.b, last.size + size)]
            else:
                runs.append(Match(i + start, j + other, size))
        if i + WINDOW >= len(old) and j + WINDOW >= len(new):
            break
        end = found[-1] if found else Match(len(left), len(right), 0)
        i, j = i + end.a + end.size, j + end.b + end.size
    return [*runs, Match(len(old), len(new), 0)]


class _Windowed(SequenceMatcher[str]):
    """``difflib``'s grouping into hunks, over runs found window by window."""

    def __init__(self, old: Sequence[str], new: Sequence[str]) -> None:
        """Compare two files.

        Args:
            old: Old lines.
            new: New lines.

        Returns:
            None

        Raises:
            None
        """
        super().__init__()
        self._runs = _equal_runs(old, new)

    def get_matching_blocks(self) -> list[Match]:
        """Return the runs of equal lines that the hunks are built from.

        Args:
            None

        Returns:
            list[Match]: The runs, in order.

        Raises:
            None
        """
        return self._runs


def _span(start: int, stop: int) -> str:
    """Write one side of a hunk header, as ``diff -u`` does.

    Args:
        start: First line, counted from 0.
        stop: Line after the last.

    Returns:
        str: ``line`` or ``line,count``; an empty range names the line before it.

    Raises:
        None
    """
    count = stop - start
    if count == 1:
        return str(start + 1)
    return f"{start + 1 if count else start},{count}"


def unified_diff(before: str, after: str, name: str) -> str:
    """Compare two versions of a file.

    Args:
        before: Old text.
        after: New text.
        name: File name for the header lines.

    Returns:
        str: The unified diff, ending with a newline; empty when the texts are equal.

    Raises:
        None
    """
    old, new = before.splitlines(keepends=True), after.splitlines(keepends=True)
    lines: list[str] = []
    for group in _Windowed(old, new).get_grouped_opcodes(3):
        (_, i1, _, j1, _), (_, _, i2, _, j2) = group[0], group[-1]
        lines.append(f"@@ -{_span(i1, i2)} +{_span(j1, j2)} @@\n")
        for tag, a1, a2, b1, b2 in group:
            if tag == "equal":
                lines += [f" {line}" for line in old[a1:a2]]
                continue
            lines += [f"-{line}" for line in old[a1:a2]]
            lines += [f"+{line}" for line in new[b1:b2]]
    if not lines:
        return ""
    header = [f"--- {name} (before)\n", f"+++ {name} (after)\n"]
    return "".join(line if line.endswith("\n") else f"{line}\n" for line in header + lines)
