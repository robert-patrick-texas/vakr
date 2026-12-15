r"""Save what ``vakr config edit`` has checked (CONF-011, E.14 decision 9).

The services must be able to read the result, other accounts must not, and
whatever somebody else saved meanwhile must stay. So a file keeps its mode
and owner, a new one gets those of the package's ``config.toml``, and the
content is compared again just before it is replaced.

Dependencies:
    vakr.lifecycle.configmerge.fileio: The backup, and the atomic write.
    vakr.credentials.policy: The group of the services.

Safety:
    ``credentials.toml`` gets no backup, and its changes are never printed. A
    new file has its final mode before it has its name.

Example:
    >>> print(changes(b"a = 1\n", b"a = 2\n", Path("x.toml")).splitlines()[-1])
    +a = 2
"""

import contextlib
import errno
import os
import re
import shutil
from datetime import datetime
from pathlib import Path

from vakr.config import project
from vakr.config.edit_check import Kind, OperatorFile
from vakr.credentials.policy import SERVICE_GROUP
from vakr.lifecycle.configmerge.diffs import unified_diff
from vakr.lifecycle.configmerge.fileio import atomic_write, commit
from vakr.paths import InstallPaths
from vakr.query.settings import read_zone

NEW_FILE_MODE = 0o640
"""With group ``vakr``, as the package gives ``config.toml``: the services can read it."""
URL_USER = re.compile(r"://[^/\s\"']*@")
"""The user name and the password in an address."""


def save(
    file: OperatorFile, before: bytes | None, after: bytes, paths: InstallPaths, folder: Path
) -> str:
    """Write the checked content.

    Args:
        file: The file.
        before: What it held when the person began; ``None`` for a new file.
        after: The new content.
        paths: Installation layout.
        folder: The private folder, for the mode of a new file.

    Returns:
        str: What became of the old content.

    Raises:
        OSError: If the write fails, or somebody else changed the file meanwhile.
    """
    path = file.path.resolve()  # through a link to the file it names, so the link stays
    if before is None:
        _write_new(path, after, folder / "mode")
        return "it is a new file"
    if file.kind is Kind.CREDENTIALS:
        atomic_write(path, after, replacing=before)
        return "no backup was made, so that no second copy of the secrets is left"
    now = datetime.now(read_zone(paths.config_dir)[0])  # the backup's name (ADR-039)
    backup = commit(paths.config_dir, [(file.path, before, after)], project.backup_root(paths), now)
    return f"the old file is in {backup}"


def _write_new(path: Path, data: bytes, template: Path) -> None:
    """Make a file that the services can read and other accounts can't.

    Args:
        path: The file.
        data: Its content.
        template: A file to make, whose mode and owner the new one takes, so
            that a credentials file is never open to others for a moment.

    Returns:
        None

    Raises:
        OSError: If it cannot be written, or somebody made it meanwhile.
    """
    template.touch()
    template.chmod(NEW_FILE_MODE)
    if os.geteuid() == 0:
        with contextlib.suppress(LookupError):  # a host without the package's accounts
            shutil.chown(template, group=SERVICE_GROUP)
    if not path.parent.is_dir():  # conf.d, which the package does not make
        path.parent.mkdir()
        path.parent.chmod(0o755)
    if path.exists():
        raise FileExistsError(errno.EEXIST, "somebody made it meanwhile", str(path))
    atomic_write(path, data, like=template)


def changes(before: bytes, after: bytes, path: Path) -> str:
    """Show the person's changes, which would be lost with the copy.

    Args:
        before: The old content.
        after: The new content.
        path: The file.

    Returns:
        str: A unified diff. The old file may have been a bad one with a
        password in a proxy's address, so none is shown.

    Raises:
        None
    """
    old, new = (URL_USER.sub("://***@", raw.decode("utf-8", errors="replace"))
                for raw in (before, after))  # fmt: skip
    return f"your changes, which are not saved:\n{unified_diff(old, new, str(path))}"
