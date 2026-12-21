"""Shared plumbing for ``vakr inventory`` and ``vakr interface`` (exit codes, files, storage).

Both commands load the effective configuration, the inventory file, and
the validation checks the same way, open the installed metadata database
the same way, and turn the same expected failures into the same exit
codes: 1 invalid input or a refused change, 2 usage, 4 the metadata
database is unavailable.

Dependencies:
    vakr.inventory: Files, settings, and validation.
    vakr.adapters.sqlite.metadata: The installed metadata database.

Safety:
    Messages name files, keys, and credential names; never secrets.

Example:
    >>> local_actor().startswith("cli:")
    True
"""

import argparse
import getpass
import json
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from vakr.adapters.sqlite.metadata import METADATA_FILE, SqliteMetadataStore, sqlite_uow_factory
from vakr.config.loader import ConfigError, load_effective_config
from vakr.domain.errors import DomainError, StorageError
from vakr.inventory.errors import InventoryError
from vakr.inventory.files import read_inventory
from vakr.inventory.model import InventoryFile
from vakr.inventory.settings import checks_for, configured_path
from vakr.inventory.snapshot import EMPTY, load_snapshot
from vakr.inventory.validate import Checks, Findings, validate
from vakr.paths import InstallPaths
from vakr.ports.migrations import MigrationError
from vakr.service.units import INVENTORY_SERVICE
from vakr.service.user import drop_to_service_user

EXIT_OK, EXIT_INVALID, EXIT_USAGE, EXIT_STORAGE = 0, 1, 2, 4

type Handler = Callable[[argparse.Namespace], int]


class StorageUnavailableError(Exception):
    """The metadata database cannot be used; exit status 4."""


EXPECTED = (InventoryError, StorageUnavailableError, ConfigError, ValueError, DomainError)
"""Failures that are a message and an exit status, and no error in vakr itself."""


def reason_of(exc: Exception) -> str:
    """Word a failure of the hourly run for the record that the health check reads.

    Args:
        exc: The failure.

    Returns:
        str: Its message where a person can act on it; else the kind of error, because the
        journal has the rest.

    Raises:
        None
    """
    if isinstance(exc, (DomainError, ValueError, StorageUnavailableError)):
        return str(exc)
    if isinstance(exc, OSError) and exc.filename:  # such as a file that only root can read
        return f"{exc.filename}: {exc.strerror}"
    return f"an error in vakr ({type(exc).__name__}); see `journalctl -u {INVENTORY_SERVICE}`"


def tell(exc: Exception) -> int:
    """Print an expected failure, and choose the exit status.

    Args:
        exc: One of ``EXPECTED``.

    Returns:
        int: Exit status.

    Raises:
        None
    """
    if isinstance(exc, InventoryError):
        text, status = "\n".join([*exc.lines, f"{exc.source}: invalid"]), EXIT_INVALID
    else:
        lost = "metadata database unavailable: " if isinstance(exc, StorageUnavailableError) else ""
        stored = isinstance(exc, (StorageUnavailableError, MigrationError, StorageError))
        text, status = f"vakr: {lost}{exc}", EXIT_STORAGE if stored else EXIT_INVALID
    # A stored name, such as one from hirdir (E.49 #34), may hold a terminal escape (E.50 #10).
    print("".join(c if c.isprintable() or c == "\n" else ascii(c)[1:-1] for c in text),
          file=sys.stderr)  # fmt: skip
    return status


def local_actor() -> str:
    """Name the operator running the command, for audit records (SEC-018).

    Args:
        None

    Returns:
        str: ``cli:<login name>``, or ``cli:unknown``.

    Raises:
        None
    """
    try:
        name = getpass.getuser().strip()
    except OSError:
        name = ""
    clean = "".join(c for c in name if c.isprintable() and not c.isspace())[:64]
    return f"cli:{clean or 'unknown'}"


def load_file(args: argparse.Namespace) -> tuple[InventoryFile | None, Path, Checks]:
    """Load configuration, the inventory file, and the validation checks.

    Args:
        args: ``config_dir``, ``file``, and ``dev``.

    Returns:
        tuple[InventoryFile | None, Path, Checks]: The file (``None`` when
        absent), its path, and the checks.

    Raises:
        ConfigError: If the configuration is invalid.
        InventoryError: If the file is invalid.
        ValueError: If a guardrail setting is invalid.
    """
    paths = InstallPaths.from_environment()
    config_dir = args.config_dir or paths.config_dir
    config = load_effective_config(config_dir)
    path = args.file or configured_path(config, config_dir)
    inv = read_inventory(path)
    checks = checks_for(config, paths.secrets_dir, development=args.dev) if inv else Checks()
    return inv, path, checks


def open_store(*, required: bool = True) -> SqliteMetadataStore | None:
    """Open the installed metadata database.

    Args:
        required: Whether a missing database is an error.

    Returns:
        SqliteMetadataStore | None: The store, or ``None`` when absent and not required.

    Raises:
        StorageUnavailableError: If it is missing and required, if this account can't look
            for it, such as in a folder that it can't search (E.50 #30), or if it cannot be
            opened.
    """
    path = InstallPaths.from_environment().state_dir / METADATA_FILE
    try:  # ``exists`` says False for a folder that this account can't search
        path.stat()
    except FileNotFoundError:
        if required:
            raise StorageUnavailableError(
                f"{path} does not exist; run `vakr db migrate` first"
            ) from None
        return None
    except OSError as exc:  # a plan against no database would be wrong
        hint = "; run it with sudo" if isinstance(exc, PermissionError) else ""
        raise StorageUnavailableError(f"{path.parent}: {exc.strerror}{hint}") from None
    try:
        return SqliteMetadataStore(path)
    except (MigrationError, StorageError) as exc:
        raise StorageUnavailableError(f"{path}: {exc}") from None


def require_store() -> SqliteMetadataStore:
    """Open the installed metadata database, which must exist.

    Args:
        None

    Returns:
        SqliteMetadataStore: The store.

    Raises:
        StorageUnavailableError: If it is missing or cannot be opened.
    """
    store = open_store(required=True)
    if store is None:  # open_store raises instead; kept for the type checker
        raise StorageUnavailableError("metadata database missing")
    return store


def guarded(run: Handler) -> Handler:
    """Wrap a handler so expected failures become messages and exit codes.

    Args:
        run: Handler taking the parsed arguments and returning an exit code.

    Returns:
        Handler: The wrapped handler.

    Raises:
        None
    """

    def handler(args: argparse.Namespace) -> int:
        """Run the command as the service user and translate failures.

        Args:
            args: Parsed arguments.

        Returns:
            int: Exit status.

        Raises:
            None
        """
        # `sudo vakr inventory apply` must not leave root-owned database,
        # WAL, or shared-memory files the collector cannot write (PKG-003).
        if (problem := drop_to_service_user()) is not None:
            print(f"vakr: {problem}", file=sys.stderr)
            return EXIT_STORAGE
        try:
            return run(args)
        except EXPECTED as exc:
            return tell(exc)

    return handler


def emit(args: argparse.Namespace, lines: Sequence[str], data: object) -> None:
    """Print text lines, or JSON with ``--json``.

    Args:
        args: Parsed arguments with ``json``.
        lines: Text output.
        data: JSON output.

    Returns:
        None

    Raises:
        None
    """
    print(json.dumps(data, indent=2, sort_keys=True) if args.json else "\n".join(lines))


def findings_for(inv: InventoryFile, checks: Checks) -> tuple[Findings, list[str]]:
    """Validate against storage if the database exists, else against nothing.

    Args:
        inv: The file.
        checks: Credential names and guardrails.

    Returns:
        tuple[Findings, list[str]]: Findings and a note when storage was absent.

    Raises:
        StorageUnavailableError: If this account can't search the database's folder, or
            the database exists but cannot be opened.
    """
    store = open_store(required=False)
    if store is None:
        note = "note: no metadata database yet; storage conflicts not checked"
        return validate(inv, EMPTY, checks), [note]
    try:
        with sqlite_uow_factory(store)() as uow:
            return validate(inv, load_snapshot(uow, inv), checks), []
    finally:
        store.close()
