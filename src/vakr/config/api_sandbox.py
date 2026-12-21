"""Whether ``vakr-api``'s unit lets it write its socket folder (15.3, CONF-009, E.50).

The packaged unit sets ``ProtectSystem=strict``: the whole file system is
read-only for the service, except the folders of ``ReadWritePaths``
(``/var/lib/vakr`` and ``/run/vakr``). A socket folder elsewhere that the
``vakr`` account may write still stops ``vakr-api`` at its start, until a
drop-in adds the folder. systemd merges the unit and its drop-ins, and
``systemctl show`` gives the result, so this module reads systemd's answer,
never the files: without that answer the API's options are not checked at
all (E.49 #25).

Dependencies:
    os.path: Symlinks followed, as systemd follows them in ``ReadWritePaths``.

Safety:
    It reads the file system only to follow symlinks and ``..``, never a file.

Example:
    >>> sandbox_problem(Path("/srv/vakr"), "strict", "/var/lib/vakr /run/vakr")[:40]
    'api.socket_path: vakr-api may not write '
    >>> sandbox_problem(Path("/run/vakr"), "strict", "/var/lib/vakr -/run/vakr") is None
    True
"""

import os.path
from pathlib import Path

READ_ONLY = {
    "strict": ("/",),
    "full": ("/usr", "/boot", "/efi", "/etc"),
    "yes": ("/usr", "/boot", "/efi"),
    "true": ("/usr", "/boot", "/efi"),
}
"""The folders that each value of systemd's ``ProtectSystem`` makes read-only."""


def sandbox_problem(folder: Path, protect: str, writable: str) -> str | None:
    """Say why ``vakr-api``'s unit keeps it from writing ``folder``.

    Args:
        folder: The socket's folder.
        protect: The unit's ``ProtectSystem``, as systemd shows it; empty when unknown.
        writable: The unit's ``ReadWritePaths``, as systemd shows it. A ``-`` or ``+`` at
            the start of a path changes nothing here.

    Returns:
        str | None: The problem, with the drop-in that solves it; ``None`` when the
        unit lets the service write the folder, or says nothing of it.

    Raises:
        None
    """
    if not _under(folder, READ_ONLY.get(protect.lower(), ())):
        return None
    if _under(folder, tuple(p.lstrip("-+") for p in writable.split())):
        return None
    return (f"api.socket_path: vakr-api may not write {folder}: its unit makes it read-only "
            f"(ProtectSystem={protect}); add a drop-in with ReadWritePaths={folder}")  # fmt: skip


def _under(folder: Path, roots: tuple[str, ...]) -> bool:
    """Say whether a folder is one of ``roots`` or inside one, with symlinks followed.

    Args:
        folder: The folder.
        roots: Absolute paths.

    Returns:
        bool: True when it is.

    Raises:
        None
    """
    real = Path(os.path.realpath(folder))  # /var/run/vakr is /run/vakr to systemd
    return any(root and real.is_relative_to(os.path.realpath(root)) for root in roots)
