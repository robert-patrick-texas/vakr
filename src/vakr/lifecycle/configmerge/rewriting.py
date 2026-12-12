r"""Write a migration into an operator file's text, changing only the lines it must.

The operator's comments say why a device or a circuit is set as it is, and
they stand above the lines they explain. ``tomlkit`` keeps them when it edits
a value, but it gathers arrays of tables by name: an inventory that lists
each site with its devices comes back with all sites first, and the comments
on the wrong records. So the migrated text is cut at its table headers and
put back in the file's own order (CFGM-002, CFGM-007).

Dependencies:
    tomlkit: Edits values and keys, keeping comments and spacing.
    tomllib: Finds where tables begin, and checks the result.

Safety:
    Pure. The new text must read exactly as the old one does in memory, or
    the rewrite is refused; a mistake here cannot reach the file. Check a
    file's content first: ``tomlkit`` is slow on thousands of dotted keys.

Example:
    >>> print(rewritten("[[a]]\nx = 1\n[[b]]\n[[a]]\nx = 2\n", (), 1), end="")
    config_version = 1
    <BLANKLINE>
    [[a]]
    x = 1
    [[b]]
    [[a]]
    x = 2
"""

import re
import tomllib
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import tomlkit
from tomlkit.exceptions import TOMLKitError

from .arrays import take_new_tables
from .documents import read_document
from .migrations import Migration, MigrationError, migration_path
from .model import VERSION_KEY, Layer
from .operations import apply_migrations

type Part = tuple[tuple[str, ...], str]
"""A table's name, and its text from its header to the next one."""

_HEADER = re.compile(r"(?m)^[ \t]*\[")
_LONE_LF = re.compile(r"(?<!\r)\n")


def rewritten(text: str, migrations: Sequence[Migration], current: int) -> str:
    """Migrate a file's text and state the current ``config_version``.

    Args:
        text: The file, which ``read_document`` reads without a problem.
        migrations: Full migration chain.
        current: The version this release reads.

    Returns:
        str: The new text.

    Raises:
        MigrationError: If the file cannot be migrated and keep its order.
    """
    found = read_document(Layer(Path(), text.encode("utf-8")), migrations, current)
    crlf = "\r\n" in text and not _LONE_LF.search(text)
    end = "\r\n" if crlf else "\n"
    # With a line end on its last line, every table can stand anywhere.
    whole = text if text.endswith("\n") else text + end
    try:
        doc = tomlkit.parse(whole)
        gathered = doc.as_string()
        path = migration_path(migrations, found.version or current, current)
        apply_migrations(doc, path)
        new = take_new_tables(doc, tomllib.loads(whole), path)
        if found.stated:
            doc[VERSION_KEY] = current
        after = doc.as_string()
        if gathered != whole:
            after = in_order(after, whole)
        for tables, source in new:
            after = above_first(after, source, tables)
        after = _LONE_LF.sub("\r\n", after) if crlf else after
        after = after if whole == text else after.removesuffix(end)
        if not found.stated:
            # The first line is the one place that parts no comment from its table.
            after = f"{VERSION_KEY} = {current}{end}{end}{after}"
        data = tomllib.loads(after)
    except (TOMLKitError, tomllib.TOMLDecodeError, RecursionError) as exc:
        raise MigrationError(f"cannot be rewritten: {exc}") from exc
    if data.pop(VERSION_KEY) != current or _pruned(data) != _pruned(found.data):
        raise MigrationError(
            "cannot be rewritten in its own order; put the tables of one kind together"
        )
    return after


def in_order(after: str, before: str) -> str:
    """Put the tables of a migrated text back in the order of the original.

    Tables of one name keep their order among themselves, so the n-th one of
    the new text goes where the n-th one was. A table that the migration
    added stays behind the one it follows.

    Args:
        after: The migrated text, its tables gathered by name.
        before: The original text.

    Returns:
        str: The migrated text, in the original order.

    Raises:
        tomllib.TOMLDecodeError: If a text is not valid TOML.
    """
    places = {part: place for place, part in enumerate(_numbered(_parts(before)))}
    parts, place = _parts(after), 0
    placed = []
    for index, part in enumerate(_numbered(parts)):
        place = places.get(part, place)
        placed.append((place, index))
    return "".join(parts[index][1] for _, index in sorted(placed))


def above_first(text: str, name: str, tables: str) -> str:
    """Put new tables above the first table of a name, and above the comment that belongs to it.

    Args:
        text: The migrated text.
        name: The array whose elements name the new tables, such as ``sites``.
        tables: The text of the new tables, with a blank line after each.

    Returns:
        str: The whole text; the new tables end it when no header has the name.

    Raises:
        tomllib.TOMLDecodeError: If the text is not valid TOML.
    """
    parts = _parts(text)
    first = next((n for n, (found, _) in enumerate(parts) if found == (name,)), len(parts))
    head = "".join(part for _, part in parts[:first])
    lines = head.splitlines(keepends=True)
    cut = len(lines)
    while first < len(parts) and cut and lines[cut - 1].lstrip().startswith("#"):
        cut -= 1
    while not _whole(lines[:cut]):  # a line that begins like a comment may end a string
        cut += 1
    gap = "\n" if cut and lines[cut - 1].strip() else ""
    rest = "".join(lines[cut:]) + "".join(part for _, part in parts[first:])
    return "".join(lines[:cut]) + gap + (tables if rest else tables.removesuffix("\n")) + rest


def _whole(lines: Sequence[str]) -> bool:
    """Tell whether lines from the start of a file end between two statements.

    Args:
        lines: The lines.

    Returns:
        bool: ``True`` when they parse alone.

    Raises:
        None
    """
    try:
        tomllib.loads("".join(lines))
    except tomllib.TOMLDecodeError:
        return False
    return True


def _numbered(parts: Sequence[Part]) -> list[tuple[tuple[str, ...], int]]:
    """Number the tables of each name.

    Args:
        parts: The tables.

    Returns:
        list[tuple[tuple[str, ...], int]]: Each one's name, and how many of
        that name stand before it.

    Raises:
        None
    """
    seen: Counter[tuple[str, ...]] = Counter()
    numbered = []
    for name, _ in parts:
        numbered.append((name, seen[name]))
        seen[name] += 1
    return numbered


def _parts(text: str) -> list[Part]:
    """Cut a TOML text at its table headers.

    A line that begins with a bracket may also stand inside a string or a
    list. Only a cut at a true header leaves text in front of it that parses
    alone, so the parser decides.

    Args:
        text: Valid TOML.

    Returns:
        list[Part]: What stands above the first header, then each table.

    Raises:
        tomllib.TOMLDecodeError: If the text is not valid TOML.
    """
    cuts = [0, *(m.start() for m in _HEADER.finditer(text) if m.start()), len(text)]
    parts: list[Part] = []
    start = 0
    for cut in cuts[1:]:
        piece = text[start:cut]
        try:
            tomllib.loads(piece)
        except tomllib.TOMLDecodeError:
            if cut == len(text):
                raise
            continue
        parts.append((_name(piece), piece))
        start = cut
    return parts


def _name(piece: str) -> tuple[str, ...]:
    """Read the name in a table's header.

    Args:
        piece: A table's text, or what stands above the first table.

    Returns:
        tuple[str, ...]: The parts of the dotted name; empty without a header.

    Raises:
        None
    """
    if not _HEADER.match(piece):
        return ()
    node: Any = tomllib.loads(piece[: piece.find("\n") + 1] or piece)
    name = []
    while node:
        ((key, node),) = node.items()
        name.append(key)
        node = node[0] if isinstance(node, list) else node
    return tuple(name)


def _pruned(data: Mapping[str, Any]) -> dict[str, Any]:
    """Drop empty tables, which a rewrite keeps when they hold comments.

    Args:
        data: Tables.

    Returns:
        dict[str, Any]: The same tables without the empty ones.

    Raises:
        None
    """
    kept = {k: _pruned(v) if isinstance(v, dict) else v for k, v in data.items()}
    return {k: v for k, v in kept.items() if v != {}}
