"""Refuse an export that vakr would refuse to read back (META-010, E.38, E.50).

An export must be a file that ``vakr config validate`` and ``vakr inventory import`` take,
so a backup or a move to the file can be used. A name that vakr stores but no longer takes
from a person, such as one with a character that can't be seen (E.41 #19) or a look-alike
space (E.49 #29), from before those rules or from hirdir, would make the file fail. So the
export is read back with the file's own reader before it is written, and any problem stops
it, naming each record, its UUID, the field and the character by its code, and the fix. A
name in another Unicode form passes: the reader puts it in NFC (E.49 #31), and the records
compare in NFC, so the file still names the same records.

Dependencies:
    vakr.inventory.files: The reader of ``inventory.toml``.
    vakr.inventory.export_data, export_render: What is exported, and its TOML text.

Safety:
    Read-only. A message names a character by its code and shows a name through ``repr``,
    which escapes every character that can't be printed.

Example:
    >>> MAX_NAMED
    5
"""

import re

from vakr.inventory.errors import InventoryError
from vakr.inventory.export_data import ExportError, ExportSet
from vakr.inventory.export_render import export_toml
from vakr.inventory.files import parse_inventory

MAX_NAMED = 5
"""Problems that a refused export names, then a count of the rest (E.50), as E.41 does."""

_AT = re.compile(r"(regions|sites|devices|interface_annotations)\[(\d+)\]\.?(.*)")
_FIX = ("rename each first: `vakr device set --name`, `vakr site rename` or the web UI; "
        "in hirdir for a record that it manages")  # fmt: skip


def _record(found: ExportSet, table: str, n: int) -> str:
    """Name the record behind a table of the export, by its name and UUID.

    Args:
        found: What is exported.
        table: ``regions``, ``sites``, ``devices`` or ``interface_annotations``.
        n: Its place in the export.

    Returns:
        str: Such as ``device 'core-1' (0199...)``.

    Raises:
        None
    """
    if table == "regions":
        r = found.regions[n]
        return f"region {r.name!r} ({r.id})"
    if table == "sites":
        s = found.sites[n]
        return f"site {s.name!r} ({s.id})"
    if table == "devices":
        d = found.devices[n].device
        return f"device {d.name!r} ({d.id})"
    i = found.interfaces[n]
    return f"interface {i.device!r} {i.interface.if_name!r} ({i.interface.id})"


def _tables(fmt: str, kind: str | None) -> frozenset[str]:
    """Name the tables that the output holds: a CSV one, the TOML each of its kind.

    Args:
        fmt: ``toml`` or ``csv``.
        kind: ``devices``, ``annotations``, or ``None`` for all.

    Returns:
        frozenset[str]: Table names, as ``inventory.toml`` writes them.

    Raises:
        None
    """
    devices = {"devices"} if fmt == "csv" else {"regions", "sites", "devices"}
    wanted = {"devices": devices, "annotations": {"interface_annotations"}}
    return frozenset(wanted.get(kind or "", devices | {"interface_annotations"}))


def require_importable(
    found: ExportSet, fmt: str, kind: str | None, toml: str | None = None
) -> None:
    """Read the export back as a file, and refuse it if vakr would refuse that file.

    Args:
        found: What is exported.
        fmt: ``toml`` or ``csv``; a CSV is judged by the same rules, for its own table.
        kind: ``devices``, ``annotations``, or ``None`` for all.
        toml: ``export_toml(found, kind)`` when the caller has it, so it is written once.

    Returns:
        None

    Raises:
        ExportError: For a table over its bound (E.26), or naming at most ``MAX_NAMED``
            records and their problems, and the fix.
    """
    tables = _tables(fmt, kind)
    try:
        parse_inventory((toml or export_toml(found, kind)).encode(), "export")
    except InventoryError as exc:
        lines, whole = [], []
        for issue in exc.issues:
            if (at := _AT.fullmatch(issue.path)) is None and issue.path in tables:
                whole.append(f"{issue.path}: {issue.reason}")  # such as too many entries
            elif at is not None and at[1] in tables:
                lines.append(f"{_record(found, at[1], int(at[2]))}: {at[3]} {issue.reason}")
        if whole:
            raise ExportError(f"the export would write a file that vakr refuses: "
                              f"{'; '.join(whole)}; narrow with --owner") from None  # fmt: skip
        if lines:
            more = [f"and {len(lines) - MAX_NAMED} more"] if len(lines) > MAX_NAMED else []
            shown = "\n  ".join([*lines[:MAX_NAMED], *more])
            raise ExportError(f"the export would write a file that vakr refuses; {_FIX}:\n"
                              f"  {shown}") from None  # fmt: skip
