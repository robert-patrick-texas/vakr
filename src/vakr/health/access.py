"""What a health check says about a file that it can't read (OPS-001, 16.3).

An account outside the ``vakr`` group can't open ``/var/lib/vakr``, nor the
secrets in ``/etc/vakr``. That says nothing about the files. A check must not
call such a database missing or broken, because the advice that follows, such
as ``vakr db migrate``, would be wrong on a healthy node.

Dependencies:
    vakr.health.model: Check result types.

Safety:
    Read-only. It looks files up and opens none: closing a database file
    would drop the locks that SQLite holds on it in this process.

Example:
    >>> readable(Path("/nonexistent/metadata.db"))
    True
"""

import os
from pathlib import Path

from vakr.health.model import CheckResult, Status


def readable(path: Path) -> bool:
    """Say whether this account can read a file, or knows that there is none.

    Args:
        path: The file.

    Returns:
        bool: ``False`` also when a folder above it is closed to this account.

    Raises:
        None
    """
    try:
        path.stat()
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return os.access(path, os.R_OK)


def unread(name: str, path: Path) -> CheckResult | None:
    """Judge a file or a folder that this account may not read (E.73 #4).

    Args:
        name: The check's name.
        path: What the check needs.

    Returns:
        CheckResult | None: UNKNOWN, with what to do; ``None`` when this account can read it, or
        knows that there is none. Root may read every file.

    Raises:
        None
    """
    if os.geteuid() == 0 or readable(path):
        return None
    return CheckResult(name, Status.UNKNOWN, f"this account can't read {path}; run as root")


def refused(name: str, exc: Exception) -> CheckResult | None:
    """Judge an error of a file, if the reason is that this account may not read it (E.73 #4).

    Args:
        name: The check's name.
        exc: The error; one of a file names it.

    Returns:
        CheckResult | None: As ``unread``; ``None`` for any other error.

    Raises:
        None
    """
    if not isinstance(exc, PermissionError) or not isinstance(exc.filename, str):
        return None
    return unread(name, Path(exc.filename))


def unread_database(name: str, path: Path, why: Exception) -> CheckResult:
    """Judge a database that a check could not read.

    Args:
        name: The check's name.
        path: The database file.
        why: What went wrong.

    Returns:
        CheckResult: UNKNOWN when this account may not read the file,
        otherwise CRITICAL. Root may read every file, so it gets CRITICAL.

    Raises:
        None
    """
    return unread(name, path) or CheckResult(name, Status.CRITICAL, f"cannot read {path}: {why}")
