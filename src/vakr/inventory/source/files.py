"""The files that a node keeps of its inventory source: the folder, the locks, a safe write (E.43).

Dependencies:
    fcntl, os: One command at a time, and files replaced whole: a temporary file, fsync, rename.

Safety:
    The files are 0640 and the folder 0750, for the ``vakr`` user and group.

Example:
    >>> with locked(Path("/var/lib/vakr")):  # doctest: +SKIP
    ...     write_whole(Path("/var/lib/vakr/inventory/source.json"), b"{}")
"""

import fcntl
import os
from collections.abc import Generator
from contextlib import ExitStack, contextmanager
from pathlib import Path

FOLDER = "inventory"
"""Under the state directory, ``/var/lib/vakr``."""
LOCK_FILE = ".lock"
APPLY_LOCK_FILE = ".apply.lock"


@contextmanager
def applying(state_dir: Path) -> Generator[None]:
    """Let one command at a time apply a bundle and remember it.

    Args:
        state_dir: The state directory.

    Yields:
        None: No other apply runs until the end. The files can still be changed.

    Raises:
        ValueError: If the lock can't be made, so that nothing could be remembered either.
    """
    with ExitStack() as held:
        try:
            held.enter_context(locked(state_dir, APPLY_LOCK_FILE))
        except OSError as exc:
            raise ValueError(f"this node can't remember an apply: {exc.strerror or exc}") from None
        yield


@contextmanager
def locked(state_dir: Path, name: str = LOCK_FILE) -> Generator[None]:
    """Let one command at a time change the files.

    Args:
        state_dir: The state directory.
        name: The lock's file.

    Yields:
        None: The folder is there, and the lock is held until the end.

    Raises:
        OSError: If the folder or the lock can't be made.
    """
    folder = state_dir / FOLDER
    folder.mkdir(mode=0o750, parents=True, exist_ok=True)
    with (folder / name).open("ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def write_whole(path: Path, data: bytes) -> None:
    """Replace a file whole, so that a reader never sees half of it.

    Args:
        path: The file, in the folder that ``locked`` made.
        data: Its new content.

    Returns:
        None

    Raises:
        OSError: If it can't be written.
    """
    part = path.with_name(path.name + ".part")
    with part.open("wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    part.chmod(0o640)
    part.replace(path)
