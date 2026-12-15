"""Self-health check for a mistake that waits for the next start (OPS-001, E.14 decision 10).

The services read the files in ``/etc/vakr`` at their start. A mistake that
somebody saves later, or a file mode that keeps the services out, shows only
at the next restart or reboot: the services then exit with 78 and stay
down. This check finds it while they still run. It is the check of ``vakr
config validate``, so the two always agree.

- WARNING: a service would refuse a file. Never CRITICAL: collection still
  works, and self-update takes an update back after a CRITICAL.
- UNKNOWN: this account can't read a file, which says nothing about the file.

Dependencies:
    vakr.config.start_check: The check that the services make at their start.
    vakr.service.user: Asks as the ``vakr`` user, because root reads every file.
    vakr.health.model: Check result types.

Safety:
    Read-only. The summary goes to a monitoring system, so it gives the kind
    of mistake and the count, never text from a file: somebody may have typed
    a community where a name belongs. ``vakr config validate`` names the mistake.

Example:
    $ sudo vakr check health
    VAKR WARNING - next_start: a service would refuse the saved files at its next start: ...
"""

import os
from pathlib import Path

from vakr.config import project
from vakr.config.edit_records import sound_config
from vakr.config.start_check import start_problem
from vakr.credentials.provider import CREDENTIALS_FILE
from vakr.health.model import CheckResult, Status
from vakr.inventory.settings import configured_path
from vakr.lifecycle.configmerge import one_line
from vakr.paths import InstallPaths
from vakr.policy.files import POLICIES_FILE
from vakr.service.user import ask_as_service_user

NAME = "next_start"
HINT = "run `sudo vakr config validate`"
MAX_PATH = 200
"""Characters of a path, which ``inventory.file`` may make long."""


def check_next_start() -> CheckResult:
    """Say whether the services would take the saved files at their next start.

    Args:
        None

    Returns:
        CheckResult: As the module docstring describes.

    Raises:
        OSError: If no child process can be started.
    """
    root = os.geteuid() == 0  # then the answer is the vakr user's, also on what it can't read
    answer = ask_as_service_user(lambda: _answer(final=root))
    if answer is None:
        return CheckResult(NAME, Status.UNKNOWN, f"could not check as the vakr user; {HINT}")
    status, _, summary = answer.partition(" ")
    return CheckResult(NAME, Status[status], summary)


def _answer(*, final: bool) -> str:
    """Make the check as the current account.

    Args:
        final: A file that this account can't read stops the services too.

    Returns:
        str: The name of the status, a space, and the summary.

    Raises:
        None
    """
    if (problem := start_problem()) is None:
        return f"{Status.OK.name} the services would take the saved files"
    if not final and (path := _unreadable()) is not None:
        return (f"{Status.UNKNOWN.name} not checked: this account can't read "
                f"{one_line(str(path), MAX_PATH)}; run as root")  # fmt: skip
    what, lines = problem
    return (f"{Status.WARNING.name} a service would refuse the saved files at its next start: "
            f"{what}: {len(lines)} problem(s); {HINT}")  # fmt: skip


def _unreadable() -> Path | None:
    """Find a file of the services that this account can't read.

    Args:
        None

    Returns:
        Path | None: The first one, or ``None`` when it can read all that exist.

    Raises:
        None
    """
    paths = InstallPaths.from_environment()
    try:
        config = sound_config(project.inspect(paths.config_dir))
    except OSError as exc:
        return Path(exc.filename or paths.config_dir)
    files = (
        configured_path(config, paths.config_dir),
        paths.config_dir / POLICIES_FILE,
        paths.secrets_dir / CREDENTIALS_FILE,
    )
    return next((file for file in files if not _readable(file)), None)


def _readable(path: Path) -> bool:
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
