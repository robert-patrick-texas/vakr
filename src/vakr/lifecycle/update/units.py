r"""Ask systemd what state units are in, as any user.

Self-update asks before and after an install, and a project's health check
asks at any time. Both need the same few properties of a unit, so this
module holds the one question and the one reading of its answer.

Dependencies:
    vakr.lifecycle.update.process: Runs ``systemctl`` without a shell.

Safety:
    Read-only and bounded by the caller's time limit. systemd answers an
    ordinary user too. No answer gives no units, never a guess.

Example:
    >>> from vakr.lifecycle.update.process import RunResult
    >>> said = "Id=a.service\nActiveState=failed\nResult=exit-code\nExecMainStatus=78\n"
    >>> units = read_units(lambda argv, **_: RunResult(0, said), "systemctl", ("a.service",), 2)
    >>> units["a.service"].reason
    'exit code 78'
"""

import time
from dataclasses import dataclass

from vakr.lifecycle.update.process import Runner

PROPERTIES = (
    "--property=Id,ActiveState,SubState,UnitFileState,Result,ExecMainStatus,InvocationID,"
    "ProtectHome,AmbientCapabilities,ProtectSystem,ReadWritePaths,Job,NRestarts,"
    "ActiveEnterTimestampMonotonic"
)


@dataclass(frozen=True, slots=True)
class Unit:
    """One unit, as systemd describes it.

    Attributes:
        state: ``active``, ``reloading``, ``inactive``, ``activating``,
            ``deactivating``, or ``failed``. A service that systemd starts
            again is ``activating``: it is ``failed`` only once systemd gave up.
        enabled: ``enabled``, ``disabled``, ``static``, ``masked``, or
            ``""`` for a unit that is not installed.
        result: Why its last run ended, such as ``success`` or ``start-limit-hit``.
        status: Exit status of its main process, or the number of the signal
            that ended it, as a text.
        sub: The state in more detail, such as ``start-pre`` or ``auto-restart``.
        run: systemd's ID of this run of the unit; each start makes a new one.
        protect_home: ``yes`` when the unit hides the home folders from the service.
        ambient: The capabilities that the unit gives the service, such as
            ``cap_net_bind_service``; empty for none.
        protect_system: ``strict``, ``full``, ``yes`` or ``no``: which folders are read-only.
        writable: The unit's ``ReadWritePaths``, its drop-ins merged, separated by spaces.
        job: The number of the job that waits for the unit or runs; empty for none.
        restarts: How often systemd itself started it again since somebody did.
        since: When it became active, microseconds of the monotonic clock.
    """

    state: str
    enabled: str
    result: str
    status: str
    sub: str = ""
    run: str = ""
    protect_home: str = ""
    ambient: str = ""
    protect_system: str = ""
    writable: str = ""
    job: str = ""
    restarts: str = ""
    since: str = ""

    @property
    def up(self) -> bool:
        """Say whether the unit runs.

        Args:
            None

        Returns:
            bool: ``True`` also while it reloads its configuration.

        Raises:
            None
        """
        return self.state in ("active", "reloading")

    @property
    def queued(self) -> bool:
        """Say whether a unit that is down has a job in systemd's queue, as in a boot.

        Args:
            None

        Returns:
            bool: ``True`` while its start waits, such as for the network.

        Raises:
            None
        """
        return self.state == "inactive" and self.job not in ("", "0")

    @property
    def tries(self) -> int:
        """Count the starts that systemd made itself.

        Args:
            None

        Returns:
            int: 0 also when systemd does not say.

        Raises:
            None
        """
        return int(self.restarts) if self.restarts.isdigit() else 0

    @property
    def active_s(self) -> float | None:
        """Say for how long the unit has been active.

        Args:
            None

        Returns:
            float | None: Seconds; ``None`` when systemd does not say.

        Raises:
            None
        """
        if not self.since.isdigit() or self.since == "0":
            return None
        return time.monotonic() - int(self.since) / 1e6

    @property
    def starting(self) -> bool:
        """Say whether a start is under way, within the unit's own time limit.

        Args:
            None

        Returns:
            bool: ``False`` also for a unit that waits for its next try.

        Raises:
            None
        """
        return self.state == "activating" and self.sub.startswith("start")

    @property
    def failed(self) -> bool:
        """Say whether systemd gave up on the unit.

        Args:
            None

        Returns:
            bool: ``True`` for the state ``failed`` only.

        Raises:
            None
        """
        return self.state == "failed"

    @property
    def reason(self) -> str:
        """Word the reason that systemd gives for the end of the last run.

        Args:
            None

        Returns:
            str: ``exit code 78``, or systemd's own word, such as ``start-limit-hit``.

        Raises:
            None
        """
        # A status of 0 here means that another command of the unit failed, such as ExecStartPre.
        exited = self.result == "exit-code" and self.status not in ("", "0")
        return f"exit code {self.status}" if exited else self.result


def read_units(
    run: Runner, systemctl: str, units: tuple[str, ...], timeout: float
) -> dict[str, Unit]:
    """Ask systemd for the state of some units.

    Args:
        run: Command runner.
        systemctl: Path of ``systemctl``.
        units: The units.
        timeout: Seconds that systemd has for the answer.

    Returns:
        dict[str, Unit]: Each unit by its name; empty when systemd did not
        answer.

    Raises:
        None
    """
    answer = run((systemctl, "show", PROPERTIES, *units), timeout=timeout)
    if answer.returncode != 0 or not answer.stdout.strip():
        return {}
    found = {}
    for block in answer.stdout.strip().split("\n\n"):
        values = dict(line.partition("=")[::2] for line in block.splitlines())
        keys = ("ActiveState", "UnitFileState", "Result", "ExecMainStatus", "SubState",
                "InvocationID", "ProtectHome", "AmbientCapabilities", "ProtectSystem",
                "ReadWritePaths", "Job", "NRestarts", "ActiveEnterTimestampMonotonic")  # fmt: skip
        found[values.get("Id", "")] = Unit(*(values.get(key, "") for key in keys))
    return found
