"""Find and read ``inventory.toml`` with a size bound (11.1, E.26).

The file lives at ``/etc/vakr/inventory.toml`` (relocated by ``VAKR_ROOT``)
unless ``inventory.file`` names another absolute path. A missing file is
not an error: a node may keep its whole inventory in the API. A file that
exists but cannot be read, is larger than 4 MiB, or is not TOML is an error
naming the file.

The file states the ``config_version`` of the other operator files, and one
written for an older release is read through the same migrations, in memory
(CFGM-007); ``vakr config upgrade`` rewrites it. A TOML import is read the
same way.

Dependencies:
    vakr.config.records: The bounded read, the TOML parser, the migrations.
    vakr.inventory.parse: Checks the document.

Safety:
    The file is read once, bounded, and parsed as data. Messages never echo
    file content beyond the TOML parser's own position report.

Example:
    >>> inventory_path(Path("/etc/vakr"), "")
    PosixPath('/etc/vakr/inventory.toml')
"""

from pathlib import Path

from vakr.config.records import RecordsError, read_bounded, tables
from vakr.inventory.errors import InventoryError, Issue
from vakr.inventory.model import DeviceEntry, InventoryFile
from vakr.inventory.parse import parse_document

INVENTORY_FILE = "inventory.toml"
"""Default file name inside the configuration directory (11.1)."""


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
    try:
        data = tables(raw)
    except RecordsError as exc:
        raise InventoryError(source, [Issue(exc.key, exc.reason)]) from None
    return parse_document(data, source, partial=partial)


def read_raw(path: Path) -> bytes | None:
    """Read a file's bytes, at most 4 MiB (E.26).

    Args:
        path: The file.

    Returns:
        bytes | None: Its content, or ``None`` when the file does not exist.

    Raises:
        InventoryError: If the file is unreadable or too large.
    """
    try:
        return read_bounded(path)
    except RecordsError as exc:
        raise InventoryError(path.name, [Issue(exc.key, exc.reason)]) from None


def filed_devices(path: Path) -> tuple[DeviceEntry, ...] | None:
    """Return the devices of an inventory file as it is now (E.90 #3).

    Args:
        path: The file.

    Returns:
        tuple[DeviceEntry, ...] | None: Them; empty where there is no file, and ``None`` where it
        can't be used: then no apply of it works either, and its own message says why.

    Raises:
        None
    """
    try:
        found = read_inventory(path)
    except InventoryError:
        return None
    return () if found is None else found.devices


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
