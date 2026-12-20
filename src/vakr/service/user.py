"""Run root-invoked maintenance commands as the ``vakr`` service user.

Operators naturally type ``sudo vakr db migrate``. If that ran as root, any
database, WAL, or shared-memory file it created would be root-owned, and the
``vakr`` services could no longer write their own data. Commands that touch
``/var/lib/vakr`` therefore switch to the service user before opening
anything, so files keep the ownership the package set up (PKG-003).
``may_write`` judges a folder for the service account from its owner and mode,
so root and every other account give the same answer (E.49).

Dependencies:
    os, pwd, stat: Look up the service account, drop privileges, read a mode.

Safety:
    Only ever lowers privileges. Without root, outside an installed node
    (``VAKR_ROOT`` set for tests), or on a host with no ``vakr`` account, it
    changes nothing.

Example:
    >>> drop_to_service_user(euid=1000) is None
    True
"""

import os
import pwd
import signal
import stat
import sys
from collections.abc import Callable

SERVICE_USER = "vakr"
ANSWER_BYTES = 4096
"""Far below what a pipe holds, so the child can write it before anybody reads."""
ANSWER_S = 10
"""Seconds for an answer: a file on a share that hangs must not leave a process each minute."""


def may_write(info: os.stat_result, user: str = SERVICE_USER) -> bool | None:
    """Return whether an account may make a file in a folder, from its owner and mode.

    The caller's own rights don't count. Access control lists are not read.

    Args:
        info: The folder's ``stat``.
        user: The account.

    Returns:
        bool | None: Whether it may; ``None`` when this host has no such account.

    Raises:
        None
    """
    try:
        entry = pwd.getpwnam(user)
    except KeyError:
        return None
    if entry.pw_uid == 0:
        return True
    if info.st_uid == entry.pw_uid:
        bits = stat.S_IWUSR | stat.S_IXUSR
    elif info.st_gid in os.getgrouplist(user, entry.pw_gid):
        bits = stat.S_IWGRP | stat.S_IXGRP
    else:
        bits = stat.S_IWOTH | stat.S_IXOTH
    return info.st_mode & bits == bits


def drop_to_service_user(user: str = SERVICE_USER, *, euid: int | None = None) -> str | None:
    """Switch the process to ``user`` when it runs as root on an installed node.

    Args:
        user: Service account to become.
        euid: Effective UID to assume, for tests; ``None`` reads the real one.

    Returns:
        str | None: ``None`` when nothing needed changing or the switch
        worked; otherwise an operator-readable reason it failed.

    Raises:
        None
    """
    if (os.geteuid() if euid is None else euid) != 0 or os.environ.get("VAKR_ROOT"):
        return None
    try:
        account = pwd.getpwnam(user)
    except KeyError:
        return None  # a development host without the package's service account
    try:
        # Groups first, then GID, then UID: after setuid the process can no
        # longer change its groups.
        os.initgroups(user, account.pw_gid)
        os.setgid(account.pw_gid)
        os.setuid(account.pw_uid)
    except OSError as exc:
        return f"cannot switch to the {user} service user: {exc.strerror}"
    os.environ["HOME"] = account.pw_dir
    return None


def in_service_child(work: Callable[[], int]) -> int:
    """Run ``work`` as the ``vakr`` user, in a child process, and stay what this process is.

    Args:
        work: What to do; returns an exit status.

    Returns:
        int: That status; 1 when the switch failed or ``work`` raised in the
        child. Without root, or under ``VAKR_ROOT``, ``work`` runs in this process.

    Raises:
        Exception: What ``work`` raises, when it runs in this process.
    """
    if os.geteuid() != 0 or os.environ.get("VAKR_ROOT"):
        return work()
    return _in_child(work)


def ask_as_service_user(work: Callable[[], str]) -> str | None:
    """Return what ``work`` says when the ``vakr`` user runs it, and stay what this process is.

    Root can read a file that the services can't, so only their own user can
    say whether they would take it.

    Args:
        work: What to ask; returns a short text.

    Returns:
        str | None: The text, at most ``ANSWER_BYTES`` long; ``None`` when the
        switch failed, or ``work`` raised or took more than ``ANSWER_S`` in
        the child. Without root, or under
        ``VAKR_ROOT``, ``work`` runs in this process.

    Raises:
        Exception: What ``work`` raises, when it runs in this process.
        OSError: If no child process can be started.
    """
    if os.geteuid() != 0 or os.environ.get("VAKR_ROOT"):
        return work()
    reader, writer = os.pipe()

    def tell() -> int:
        """Send the answer to the parent, which reads it when the child has ended.

        Args:
            None

        Returns:
            int: 0.

        Raises:
            Exception: What ``work`` raises.
        """
        signal.alarm(ANSWER_S)  # ends the child, also when the parent is gone
        os.write(writer, work().encode()[:ANSWER_BYTES])
        return 0

    with os.fdopen(reader, encoding="utf-8", errors="replace") as answer:
        try:
            status = _in_child(tell)
        finally:
            os.close(writer)
        return answer.read() if status == 0 else None


def _in_child(work: Callable[[], int]) -> int:  # pragma: no cover - root on an installed node
    """Run ``work`` in a child process that becomes the ``vakr`` user first.

    Args:
        work: What to do; returns the child's exit status.

    Returns:
        int: That status; 1 when the switch failed or ``work`` raised.

    Raises:
        None
    """
    sys.stdout.flush()
    sys.stderr.flush()
    child = os.fork()
    if child == 0:
        code = 1
        try:
            if drop_to_service_user() is None:
                code = work()
        finally:
            sys.stdout.flush()
            sys.stderr.flush()
            os._exit(code)
    _, state = os.waitpid(child, 0)
    return os.waitstatus_to_exitcode(state)
