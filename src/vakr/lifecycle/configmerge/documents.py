r"""Read one operator file and bring it to the current ``config_version`` in memory.

Every file an operator edits follows one rule, whether it holds options
(``config.toml``) or records (an inventory of devices): it states a
``config_version``, a file that states none counts as version 1, an older
one is migrated, and one newer than the release is refused (CFGM-002,
CFGM-007). This module is that rule, so each kind of file keeps only the
checks of its own content.

Dependencies:
    tomllib: Strict parsing.
    tomlkit: The migrated text, with the operator's comments.

Safety:
    Reads bytes the caller supplies and writes nothing. Messages name the
    file, line, and key, never a value.

Example:
    >>> from pathlib import Path
    >>> found = read_document(Layer(Path("x.toml"), b"[a]\nb = 1\n"), (), 1)
    >>> found.data, found.version, found.issues
    ({'a': {'b': 1}}, 1, ())
"""

import tomllib
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import tomlkit
from tomlkit.exceptions import TOMLKitError

from .lines import key_lines
from .migrations import BASE_VERSION, Migration, MigrationError, migration_path
from .model import VERSION_KEY, Issue, Layer, Origin
from .operations import apply_migrations


@dataclass(frozen=True, slots=True)
class Document:
    """One operator file, as the current schema version reads it.

    Attributes:
        data: Its tables without ``config_version``; empty when it cannot be
            parsed or migrated.
        version: The version it states, 1 when it states none; ``None`` when
            it is not TOML.
        lines: 1-based line of each key of the original text.
        migrated: The file's text at the current version, comments kept;
            ``None`` when it already states that version, or has problems.
        issues: What stopped the reading.
    """

    data: dict[str, Any] = field(default_factory=dict)
    version: int | None = None
    lines: dict[str, int] = field(default_factory=dict)
    migrated: str | None = None
    issues: tuple[Issue, ...] = ()


def read_document(layer: Layer, migrations: Sequence[Migration], current: int) -> Document:
    """Parse a file, check its version, and migrate it in memory if it is older.

    Args:
        layer: The file.
        migrations: Full migration chain.
        current: The version this release reads.

    Returns:
        Document: The file's content at ``current``, or what is wrong with it.

    Raises:
        None
    """
    path = str(layer.path)
    try:
        text = layer.raw.decode("utf-8")
        data = tomllib.loads(text)
    except UnicodeDecodeError:
        return Document(issues=(Issue(Origin(path), "", "file is not valid UTF-8"),))
    except tomllib.TOMLDecodeError as exc:
        issue = Issue(Origin(path, exc.lineno), "", f"invalid TOML: {exc.msg}")
        return Document(issues=(issue,))
    lines = key_lines(text)
    where = Origin(path, lines.get(VERSION_KEY))
    stated = data.pop(VERSION_KEY, None)
    version = BASE_VERSION if stated is None else stated
    if isinstance(version, bool) or not isinstance(version, int) or version < BASE_VERSION:
        issue = Issue(where, VERSION_KEY, "must be a positive integer")
        return Document(data, current, lines, issues=(issue,))
    if stated == current:
        return Document(data, version, lines)
    try:
        doc = tomlkit.parse(text)
        apply_migrations(doc, migration_path(migrations, version, current))
    except (MigrationError, TOMLKitError) as exc:
        return Document({}, version, lines, issues=(Issue(where, VERSION_KEY, str(exc)),))
    if stated is not None:
        doc[VERSION_KEY] = current
    data = doc.unwrap()
    data.pop(VERSION_KEY, None)
    return Document(data, version, lines, _stamped(doc.as_string(), stated is None, current))


def _stamped(text: str, missing: bool, current: int) -> str:
    """Give a file that never stated its version one, so later upgrades know where it stands.

    The first line is the one place that never parts a comment from the
    table below it.

    Args:
        text: The migrated text.
        missing: Whether the file states no version.
        current: The version to state.

    Returns:
        str: The text, with the version on top when it was missing.

    Raises:
        None
    """
    end = "\r\n" if "\r\n" in text else "\n"
    return f"{VERSION_KEY} = {current}{end}{end}{text}" if missing else text
