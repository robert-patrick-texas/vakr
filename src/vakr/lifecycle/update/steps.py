"""The steps around an install: hooks, and what keeps the running services running (UPD-006).

The install transaction and the operations that start it share these. Each
step says what it did as an event, and returns why it failed as a text for
the summary, so the transaction alone decides what to undo.

Dependencies:
    vakr.lifecycle.update.services: The units, asked through ``systemctl``.
    vakr.lifecycle.update.model: Toolkit, hooks, and outcome types.

Safety:
    ``refused_files`` changes nothing. ``install`` runs the package manager
    on a file that the caller has verified.

Example:
    >>> run_hooks(kit, kit.hooks)  # doctest: +SKIP
    'health check failed (exit 2)'
"""

from collections.abc import Mapping
from pathlib import Path

from vakr.lifecycle.update.journal import PRIORITY_ERROR, PRIORITY_WARNING
from vakr.lifecycle.update.model import Hook, Outcome, Toolkit
from vakr.lifecycle.update.process import RunResult
from vakr.lifecycle.update.versions import Version


def run_hooks(kit: Toolkit, hooks: tuple[Hook, ...]) -> str | None:
    """Run hooks in order, stopping at the first failure.

    Args:
        kit: Toolkit with the runner and emitter.
        hooks: Hooks to run.

    Returns:
        str | None: Failure description, or ``None`` when all passed.

    Raises:
        None
    """
    for hook in hooks:
        result = kit.run(hook.argv)
        if result.returncode in hook.skip_codes:
            kit.emit(
                "update.hook.skipped", f"{hook.name}: not available (exit {result.returncode})"
            )
        elif result.returncode in hook.ok_codes:
            kit.emit("update.hook.ok", f"{hook.name}: ok")
        else:
            detail = result.tail(5)
            return f"{hook.name} failed (exit {result.returncode}){': ' + detail if detail else ''}"
    return None


def install(kit: Toolkit, package: Path) -> RunResult:
    """Install a package whose script restarts the services, however often they started lately.

    The script of an older release does not clear the start limits itself.

    Args:
        kit: Toolkit with the installer and the services.
        package: Verified package file.

    Returns:
        RunResult: The installer's outcome.

    Raises:
        None
    """
    kit.services.clear_start_limits()
    return kit.installer(package)


def note_running(kit: Toolkit) -> dict[str, str]:
    """Note which services run now, and say when systemd cannot tell.

    Args:
        kit: Toolkit with the services and emitter.

    Returns:
        dict[str, str]: The run of each unit that is up.

    Raises:
        None
    """
    if (running := kit.services.running()) is None:
        message = "systemd did not answer, so the services are not checked after the update"
        kit.emit("update.services.unknown", message, PRIORITY_WARNING)
    return running or {}


def refused_files(kit: Toolkit, current: Version) -> Outcome | None:
    """Stop before anything changes when a restart would stop what runs now (E.14 decision 8).

    A running service read its files at its start. If the installed release
    refuses them as they are now, then neither an update nor its rollback
    can bring the service back. With no service running, the update may be
    the cure, so it goes on.

    Args:
        kit: Toolkit with the checks and the services.
        current: Installed version.

    Returns:
        Outcome | None: ``refused``, or ``None`` to go on.

    Raises:
        None
    """
    if not kit.services.running() or (failure := run_hooks(kit, kit.before)) is None:
        return None
    message = (f"nothing was changed: a restart would stop the services that run now; {failure}; "
               "correct that, then update again")  # fmt: skip
    kit.emit("update.refused", message, PRIORITY_ERROR)
    return Outcome("refused", message, current.semver())


def run_again(kit: Toolkit, before: Mapping[str, str], step: str) -> str | None:
    """Check that the services that ran before an install run after it (UPD-006).

    Args:
        kit: Toolkit with the services and emitter.
        before: The run of each unit that was up before.
        step: What was done, ``"update"`` or ``"rollback"``.

    Returns:
        str | None: Failure description, or ``None`` when all of them run.

    Raises:
        None
    """
    if down := kit.services.stopped(before):
        first = down[0].partition(" ")[0]
        return f"not running after the {step}: {', '.join(down)}; see journalctl -u {first}"
    if before:
        kit.emit("update.services.ok", f"running after the {step}: {', '.join(before)}")
    return None
