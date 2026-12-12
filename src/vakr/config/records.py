r"""Read files of records: the inventory and the policy rules (CFGM-007, E.26).

``inventory.toml`` and ``policies.toml`` hold records, not options, so the
option catalog does not describe them. They share everything else with
``config.toml``: one ``config_version``, one chain of migrations, and the
rule that an older file is read through them, in memory, until ``vakr config
upgrade`` rewrites it. This module reads such a file; ``vakr.inventory.files``
and ``vakr.policy.files`` check what it holds.

Dependencies:
    vakr.config.project: The migrations and the version this release reads.
    vakr.lifecycle.configmerge: The TOML parser and the migrations' rule.

Safety:
    A file is read once, bounded, and parsed as data; a named pipe or a
    device in its place is refused. Messages give a line or a key, never the
    file's content.

Example:
    >>> tables(b"[[sites]]\nname = 'dal1'\n")
    {'sites': [{'name': 'dal1'}]}
"""

from pathlib import Path
from typing import Any

from vakr.config import project
from vakr.lifecycle.configmerge import Layer, read_document, read_regular

MAX_FILE_BYTES = 4 * 1024 * 1024
"""Largest file of records read (E.18, E.26); a larger one is refused."""


class RecordsError(ValueError):
    """A file of records cannot be read.

    Attributes:
        key: The key at fault; empty when it is the whole file.
        reason: What is wrong.
    """

    def __init__(self, key: str, reason: str) -> None:
        """Record the problem.

        Args:
            key: The key at fault, or ``""``.
            reason: What is wrong.

        Returns:
            None

        Raises:
            None
        """
        self.key, self.reason = key, reason
        super().__init__(f"{key}: {reason}" if key else reason)


def read_bounded(path: Path) -> bytes | None:
    """Read a file's bytes, at most ``MAX_FILE_BYTES``.

    Args:
        path: The file.

    Returns:
        bytes | None: Its content, or ``None`` when it does not exist.

    Raises:
        RecordsError: If the file is unreadable or too large.
    """
    try:
        raw = read_regular(path, MAX_FILE_BYTES)
    except OSError as exc:
        raise RecordsError("", f"cannot read: {exc.strerror}") from None
    if raw is not None and len(raw) > MAX_FILE_BYTES:
        raise RecordsError("", f"larger than {MAX_FILE_BYTES} bytes (E.26)")
    return raw


def tables(raw: bytes) -> dict[str, Any]:
    """Parse a TOML file of records, migrating an older one in memory.

    Args:
        raw: File content, from ``read_bounded``.

    Returns:
        dict[str, Any]: Its tables at the current version, without
        ``config_version``.

    Raises:
        RecordsError: If it is not TOML, or states a version that this
            release does not read.
    """
    current = project.catalog().config_version
    found = read_document(Layer(Path(), raw), project.migrations(), current)
    for issue in found.issues:
        line = f" (line {issue.origin.line})" if issue.origin.line else ""
        raise RecordsError(issue.key, issue.message + line)
    return found.data


def stated_version(path: Path) -> int | None:
    """Read which ``config_version`` a file of records is at.

    Args:
        path: The file, valid or not.

    Returns:
        int | None: The version, 1 for a file that states none; ``None``
        when the file does not exist or cannot be read.

    Raises:
        None
    """
    try:
        raw = read_bounded(path)
    except RecordsError:
        return None
    if raw is None:
        return None
    current = project.catalog().config_version
    return read_document(Layer(path, raw), project.migrations(), current).version
