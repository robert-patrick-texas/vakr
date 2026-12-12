"""Find and read ``inventory.toml`` with a size bound (11.1, E.26).

The file lives at ``/etc/vakr/inventory.toml`` (relocated by ``VAKR_ROOT``)
unless ``inventory.file`` names another absolute path. A missing file is
not an error: a node may keep its whole inventory in the API. A file that
exists but cannot be read, is larger than ``MAX_FILE_BYTES``, or is not
TOML is an error naming the file.

The file states the ``config_version`` of the other operator files, and one
written for an older release is read through the same migrations, in memory
(CFGM-007); ``vakr config upgrade`` rewrites it. A TOML import is read the
same way.

Dependencies:
    vakr.config.project: The migrations and the version this release reads.
    vakr.lifecycle.configmerge: The TOML parser and the migrations' rule.
    vakr.inventory.parse: Checks the document.

Safety:
    The file is read once, bounded, and parsed as data. Messages never echo
    file content beyond the TOML parser's own position report.

Example:
    >>> inventory_path(Path("/etc/vakr"), "")
    PosixPath('/etc/vakr/inventory.toml')
"""

from pathlib import Path

from vakr.config import project
from vakr.inventory.errors import InventoryError, Issue
from vakr.inventory.model import InventoryFile
from vakr.inventory.parse import parse_document
from vakr.lifecycle.configmerge import Layer, read_document

INVENTORY_FILE = "inventory.toml"
"""Default file name inside the configuration directory (11.1)."""

MAX_FILE_BYTES = 4 * 1024 * 1024
"""Largest inventory file read (E.26), the same bound as policy files (E.18)."""


def inventory_path(config_dir: Path, configured: str) -> Path:
    """Return the inventory file location.

    Args:
        config_dir: The configuration directory, normally ``/etc/vakr``.
        configured: ``inventory.file``; empty means the default location.

    Returns:
        Path: The file to read.

    Raises:
        None
    """
    return Path(configured) if configured else config_dir / INVENTORY_FILE


def read_raw(path: Path) -> bytes | None:
    """Read an inventory file's bytes, at most ``MAX_FILE_BYTES``.

    Args:
        path: The file.

    Returns:
        bytes | None: Its content, or ``None`` when the file does not exist.

    Raises:
        InventoryError: If the file is unreadable or too large.
    """
    try:
        with path.open("rb") as handle:
            raw = handle.read(MAX_FILE_BYTES + 1)
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise InventoryError(path.name, [Issue("", f"cannot read: {exc.strerror}")]) from None
    check_size(raw, path.name)
    return raw


def check_size(raw: bytes, source: str) -> None:
    """Refuse content larger than ``MAX_FILE_BYTES``.

    Args:
        raw: File content.
        source: File name for messages.

    Returns:
        None

    Raises:
        InventoryError: If it is too large.
    """
    if len(raw) > MAX_FILE_BYTES:
        raise InventoryError(source, [Issue("", f"larger than {MAX_FILE_BYTES} bytes (E.26)")])


def parse_inventory(raw: bytes, source: str, *, partial: bool = False) -> InventoryFile:
    """Check a file in the ``inventory.toml`` format, migrating an older one in memory.

    Args:
        raw: File content.
        source: File name for messages.
        partial: A TOML import (E.38), whose devices may leave out ``address``.

    Returns:
        InventoryFile: The checked entries.

    Raises:
        InventoryError: If it is not TOML, states a version this release
            does not read, or has invalid entries.
    """
    found = read_document(
        Layer(Path(source), raw), project.migrations(), project.catalog().config_version
    )
    if found.issues:
        raise InventoryError(source, [
            Issue(i.key, i.message + (f" (line {i.origin.line})" if i.origin.line else ""))
            for i in found.issues])  # fmt: skip
    return parse_document(found.data, source, partial=partial)


def read_inventory(path: Path) -> InventoryFile | None:
    """Read and check an inventory file.

    Args:
        path: The file.

    Returns:
        InventoryFile | None: The checked entries, or ``None`` when the file
        does not exist.

    Raises:
        InventoryError: If the file is unreadable, too large, not TOML, or
            has invalid entries.
    """
    raw = read_raw(path)
    return None if raw is None else parse_inventory(raw, path.name)
