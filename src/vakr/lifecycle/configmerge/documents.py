r"""Read one operator file at the current ``config_version``, in memory.

Every file an operator edits follows one rule, whether it holds options
(``config.toml``) or records (an inventory of devices): it states a
``config_version``, a file that states none counts as version 1, an older
one is migrated, and one newer than the release is refused (CFGM-002,
CFGM-007). This module is that rule, so each kind of file keeps only the
checks of its own content. ``rewriting`` writes the same migration into the
file's text.

Dependencies:
    tomllib: Strict parsing. The migrations run on its plain tables, so
        reading takes time in proportion to the file, whatever it holds.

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
        stated: Whether it states a version.
        lines: 1-based line of each key of the original text.
        issues: What stopped the reading.
    """

    data: dict[str, Any] = field(default_factory=dict)
    version: int | None = None
    stated: bool = False
    lines: dict[str, int] = field(default_factory=dict)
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
    except RecursionError:
        return Document(issues=(Issue(Origin(path), "", "nested too deeply to read"),))
    lines = key_lines(text)
    where = Origin(path, lines.get(VERSION_KEY))
    stated = VERSION_KEY in data
    version = data.pop(VERSION_KEY, BASE_VERSION)
    if isinstance(version, bool) or not isinstance(version, int) or version < BASE_VERSION:
        issue = Issue(where, VERSION_KEY, "must be a positive integer")
        return Document(data, current, stated, lines, (issue,))
    try:
        apply_migrations(data, migration_path(migrations, version, current))
    except MigrationError as exc:
        return Document({}, version, stated, lines, (Issue(where, VERSION_KEY, str(exc)),))
    return Document(data, version, stated, lines)
