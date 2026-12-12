"""Crash-safe writes of operator configuration, with backups and rollback.

A configuration upgrade runs unattended from self-update on production
hosts. A power cut or full disk halfway through must never leave a truncated
``config.toml`` that stops collection. Every write therefore goes to a
temporary file in the same directory, is fsynced, and is renamed over the
original; a timestamped backup is written first; and if any file of a
multi-file change fails, files already replaced are restored to their
original bytes (CFGM-002, CFGM-003). A file that someone edits meanwhile is
left as they wrote it.

Dependencies:
    os, tempfile: fsync, atomic rename, and same-directory temporary files.

Safety:
    Replaced files keep their permission bits and, when the process may set
    it, their owner, so ``root:vakr 0640`` files stay readable by services.

Example:
    >>> stamp(datetime(2026, 10, 20, 1, 2, 3, tzinfo=UTC))
    '20261020T010203+0000'
"""

import contextlib
import errno
import os
import stat
import tempfile
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

NEW_FILE_MODE = 0o644
"""Mode for newly created configuration files, which never hold secrets (SEC-001)."""


def stamp(now: datetime | None = None) -> str:
    """Format a time for a backup directory name, with its offset from UTC.

    The caller gives the moment in the zone the name shows (a project's
    master time zone); the offset tells apart two names in the hour that
    comes twice when clocks go back.

    Args:
        now: Aware moment to format; ``None`` means now, in UTC.

    Returns:
        str: ``YYYYMMDDTHHMMSS±HHMM``, such as ``20261019T210203-0400``.

    Raises:
        None
    """
    return (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%S%z")


class NotRestoredError(OSError):
    """A change of several files failed, and some could not be put back."""


def read_regular(path: Path, limit: int) -> bytes | None:
    """Read a regular file, one byte past ``limit`` at most.

    Args:
        path: The file. Anything else there, such as a named pipe, which
            could block the reader for ever, is refused.
        limit: Most bytes the caller accepts.

    Returns:
        bytes | None: Its content, longer than ``limit`` when the file is;
        ``None`` when it does not exist.

    Raises:
        OSError: If it cannot be read, or is not a regular file.
    """
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise OSError(errno.EINVAL, "not a regular file", str(path))
        with open(descriptor, "rb", closefd=False) as stream:
            return stream.read(limit + 1)
    finally:
        os.close(descriptor)


def is_inside(path: Path, directory: Path) -> bool:
    """Tell whether a file, its links followed, is inside a directory.

    Args:
        path: The file, which need not exist.
        directory: The directory.

    Returns:
        bool: ``True`` when it is. A path written as outside is not looked
        up, because its file system may not answer.

    Raises:
        None
    """
    return path.is_relative_to(directory) and path.resolve().is_relative_to(directory.resolve())


def atomic_write(
    path: Path, data: bytes, like: Path | None = None, *, replacing: bytes | None = None
) -> None:
    """Replace ``path`` with ``data`` so readers see the old or new file, never a mix.

    Args:
        path: Destination file.
        data: Complete new content.
        like: File whose mode and owner to copy; defaults to ``path`` itself
            when it exists.
        replacing: Content the file must still have; ``None`` does not look.

    Returns:
        None

    Raises:
        OSError: If the temporary file cannot be written or renamed, or the
            file no longer holds ``replacing``.
    """
    template = like if like is not None and like.exists() else path
    info = template.stat() if template.exists() else None
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    temp_path = Path(temporary)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
            # By descriptor, never by name: whoever owns the directory could put a
            # link to another file under the temporary name while root works here.
            os.fchmod(stream.fileno(), stat.S_IMODE(info.st_mode) if info else NEW_FILE_MODE)
            if info and (info.st_uid, info.st_gid) != (os.geteuid(), os.getegid()):
                # Only root can give a file away; elsewhere keeping the mode is the best we can do.
                with contextlib.suppress(PermissionError):
                    os.fchown(stream.fileno(), info.st_uid, info.st_gid)
            stream.flush()
            os.fsync(stream.fileno())
        if replacing is not None and path.read_bytes() != replacing:
            raise OSError(errno.EBUSY, "changed meanwhile; run the command again", str(path))
        temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)
    _fsync_directory(path.parent)


def _fsync_directory(directory: Path) -> None:
    """Flush a directory entry so a completed rename survives a crash.

    Args:
        directory: Directory containing the renamed file.

    Returns:
        None

    Raises:
        OSError: If the directory cannot be opened.
    """
    descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def write_backup(
    base: Path, originals: Sequence[tuple[Path, bytes]], root: Path, now: datetime | None = None
) -> Path:
    """Copy original file contents into a new timestamped backup directory.

    Args:
        base: Directory the backed-up paths are relative to (the config dir).
        originals: ``(path, original bytes)`` pairs.
        root: Directory under which ``<timestamp>/`` is created.
        now: Backup time; ``None`` means now.

    Returns:
        Path: The new backup directory.

    Raises:
        OSError: If the backup cannot be written; operator files are untouched.
    """
    name = stamp(now)
    target, suffix = root / name, 1
    while target.exists():
        target, suffix = root / f"{name}-{suffix}", suffix + 1
    target.mkdir(parents=True, mode=0o750)
    for path, raw in originals:
        # A file from elsewhere keeps its whole path, so it cannot replace one of the base's.
        relative = path.relative_to(base if path.is_relative_to(base) else path.anchor)
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(destination, raw, like=path)
    return target


def commit(
    base: Path,
    changes: Sequence[tuple[Path, bytes | None, bytes]],
    backup_root: Path,
    now: datetime | None = None,
) -> Path:
    """Back up, then atomically write, several files as one change.

    Args:
        base: Configuration directory, for backup-relative paths.
        changes: ``(path, original bytes or None for a new file, new bytes)``.
        backup_root: Directory receiving the timestamped backup.
        now: Backup time; ``None`` means now.

    Returns:
        Path: The backup directory.

    Raises:
        NotRestoredError: If a write fails and a file could not be restored;
            it names each one, and the backup.
        OSError: If a write fails; files already replaced are restored to
            their original bytes (new files are removed) before re-raising.
    """
    originals = [(path, before) for path, before, _ in changes if before is not None]
    backup = write_backup(base, originals, backup_root, now)
    # Through a link to the file it names, so the link stays.
    real = [(p.resolve() if p.is_symlink() else p, before, after) for p, before, after in changes]
    try:
        for path, before, after in real:
            atomic_write(path, after, replacing=before)
    except OSError as exc:
        # Every file, also the one that failed: it may have been replaced first.
        if lost := [str(p) for p, before, after in real if not _put_back(p, before, after)]:
            why = f"{exc}; not put back: {', '.join(lost)}; the old content is in {backup}"
            raise NotRestoredError(why) from exc
        raise
    return backup


def _put_back(path: Path, before: bytes | None, after: bytes) -> bool:
    """Undo the write of one file, if it happened.

    Args:
        path: The file.
        before: Its original content; ``None`` for a new file.
        after: The content that a write gave it.

    Returns:
        bool: Whether the file no longer holds ``after``. A file that holds
        something else was never written, or someone has edited it since.

    Raises:
        None
    """
    with contextlib.suppress(OSError):
        if _content(path) == after:
            # A failure here may come after the rename, so the content decides.
            with contextlib.suppress(OSError):
                path.unlink() if before is None else atomic_write(path, before)
        return _content(path) != after
    return False


def _content(path: Path) -> bytes | None:
    """Read a file back.

    Args:
        path: The file.

    Returns:
        bytes | None: Its content, or ``None`` when it does not exist.

    Raises:
        OSError: If it cannot be read.
    """
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None
