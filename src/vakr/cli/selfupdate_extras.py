"""Post-install details for ``vakr self-update``: health settle and new options.

Two operator needs sit between "the package installed" and "the update is
done". First, services restarted by the update can look unhealthy for a few
seconds, and a health check that runs too early would roll back a good
release. Second, a release may add configuration options, which operators
should see without having to diff files (CFGM-004).

Dependencies:
    vakr.lifecycle.update.model: The post-install ``Hook`` type.
    vakr.lifecycle.update.process: Runs the newly installed binary.
    vakr.service.units: The services that a rollback restarts.

Safety:
    The settle window travels in an environment variable that older
    releases ignore, so the hook stays compatible when an operator
    explicitly installs an older version. Listing new options is
    informational and never fails an update.

Example:
    >>> health_hook("/opt/vakr/venv/bin/vakr", 30).argv[:2]
    ('/usr/bin/env', 'VAKR_HEALTH_RETRY_FOR=30')
"""

from collections.abc import Callable, Sequence

from vakr.cli.cmd_check import RETRY_ENV, WATCHED_ENV
from vakr.config.start_check import RUNNING_ENV
from vakr.lifecycle.update.model import Hook
from vakr.lifecycle.update.process import RunResult
from vakr.paths import InstallPaths
from vakr.service.units import UNITS

ENV = "/usr/bin/env"
NEEDRESTART = "etc/needrestart/conf.d/vakr-unfinished.conf"
"""Keeps needrestart from restarting vakr while an installation is not finished."""


def health_hook(new_vakr: str, settle_seconds: int) -> Hook:
    """Build the final post-install hook: the new binary's health check.

    Args:
        new_vakr: Path of the newly installed ``vakr`` executable.
        settle_seconds: How long to keep re-checking while CRITICAL.

    Returns:
        Hook: Runs ``check health``. WARNING and UNKNOWN count as success,
        because only CRITICAL means the new release is broken; the retry
        variable also tells ``check health`` to count host-setting checks
        (ICMP permission) as warnings, which a rollback could not fix. The
        second variable does that for a failed service: the updater checks
        the services that ran before, and one that had failed before must
        not hold an update back (E.14 decision 7).

    Raises:
        None
    """
    gate = (f"{RETRY_ENV}={max(0, settle_seconds)}", f"{WATCHED_ENV}=1")
    argv = (ENV, *gate, new_vakr, "check", "health")
    return Hook("health check", argv, ok_codes=frozenset({0, 1, 3}))


def update_hooks(
    paths: InstallPaths, systemctl: str, settle_seconds: int
) -> tuple[tuple[Hook, ...], tuple[Hook, ...], tuple[Hook, ...]]:
    """Build the commands around an install: before it, after it, and after a rollback.

    The start check comes first each time: nothing restarts the services
    before the release that is installed at that moment takes the files as
    they are (E.14 decision 8).

    Args:
        paths: Installation paths.
        systemctl: Path of ``systemctl``.
        settle_seconds: How long to keep re-checking while CRITICAL.

    Returns:
        tuple[tuple[Hook, ...], tuple[Hook, ...], tuple[Hook, ...]]: The three lists.

    Raises:
        None
    """
    vakr = str(paths.opt_dir / "venv/bin/vakr")
    start = Hook("start check", (ENV, f"{RUNNING_ENV}=1", vakr, "config", "validate"))
    # No restart after an install: the package's postinst already restarts the services,
    # and a second restart cost another gap in collection (E.36 decision 6). A rollback
    # still needs one, because it restores the configuration and the database after the
    # reinstalled package restarted. The target starts a service that had failed; a
    # service that runs without the target is restarted by its name.
    # systemd answers 1 when any unit fails, also one that was dead before: the updater
    # judges those that ran. It answers 1 too for the counter of a unit it has not loaded.
    any_unit = frozenset({0, 1})
    restart = Hook("restart services", (systemctl, "try-restart", "vakr.target", *UNITS), any_unit)
    clear = Hook("clear start limits", (systemctl, "reset-failed", *UNITS), any_unit)
    # The restored database may be older than the release that is installed now: its own,
    # when the package could not be reinstalled.
    migrate = Hook("db migrate", (vakr, "db", "migrate"))
    marks = (str(paths.unfinished), str(paths.root / NEEDRESTART))
    finish = Hook("finish", ("/usr/bin/rm", "-f", *marks))  # as the postinst does at its end
    after = (
        start,
        # Exit 3 means "not implemented yet" until the config upgrade command lands.
        Hook("config upgrade", (vakr, "config", "upgrade"), skip_codes=frozenset({3})),
        health_hook(vakr, settle_seconds),
    )
    return (start,), after, (start, migrate, finish, clear, restart)


def new_options_lines(
    new_vakr: str, from_version: str, run: Callable[[Sequence[str]], RunResult]
) -> list[str]:
    """Describe options the new release added since ``from_version``.

    Args:
        new_vakr: Path of the newly installed ``vakr`` executable.
        from_version: Version that was installed before the update.
        run: Command runner (``run_command`` in production).

    Returns:
        list[str]: Lines to print, or an empty list when nothing was added
        or the listing is unavailable.

    Raises:
        None
    """
    if not from_version:
        return []
    result = run((new_vakr, "config", "new-options", "--since", from_version))
    listing = result.stdout.strip() or "none: 0"
    # The listing starts "options added since X: N"; N == 0 means nothing new.
    header, *body = listing.splitlines()
    if result.returncode != 0 or header.endswith(": 0") or not body:
        return []
    count = header.rsplit(": ", 1)[-1]
    return [
        "",
        f"{count} new configuration options since {from_version} (packaged defaults apply):",
        *body,
        "To add them to your files as commented examples: vakr config new-options --annotate",
    ]
