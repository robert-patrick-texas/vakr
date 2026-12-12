r"""The services across an update: what ran before must run after (UPD-006, E.14).

A package's install script restarts the project's services, and a rollback
restarts them again. Two things can go wrong there without any command
failing. systemd refuses a start beyond a unit's start limit, and it counts
the restarts of updates too. And a service of the new release may stop right
after it started. Either way monitoring would stop while the update reports
success, so the updater clears the counters before each restart, and asks
systemd afterwards whether the services that ran before run again.

Dependencies:
    vakr.lifecycle.update.process: Runs ``systemctl``.
    vakr.lifecycle.update.units: The question to systemd.

Safety:
    Only reads states and clears counters; it starts and stops nothing. The
    wait is bounded: the settle time, or ``START_S`` for a slow start, then
    ``STEADY_S``.

Example:
    >>> from vakr.lifecycle.update.process import RunResult
    >>> said = RunResult(0, "Id=a.service\nActiveState=active\nInvocationID=7c1e\n")
    >>> up = Services(lambda argv, **_: said, "systemctl", ("a.service",), 30)
    >>> up.running()
    {'a.service': '7c1e'}
"""

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from vakr.lifecycle.update.process import Runner
from vakr.lifecycle.update.units import Unit, read_units

STEADY_S = 5.0
"""Seconds in a row that a service must be up, so one that starts and dies is seen (E.14)."""
POLL_S = 1.0
START_S = 180.0
"""Longest wait for a service whose start is under way; its own time limit is shorter (E.14)."""
ANSWER_S = 10.0
"""Seconds that systemd has for one answer."""
UP = frozenset({"active", "reloading"})


@dataclass(frozen=True, slots=True)
class Services:
    """The units that an update restarts, asked through ``systemctl``.

    Attributes:
        run: Command runner.
        systemctl: Path of ``systemctl``.
        units: Every unit that the package restarts.
        settle_s: Seconds that a unit may take to come up after an install.
        clock: Monotonic clock, injectable for tests.
        sleep: Sleep function, injectable for tests.
    """

    run: Runner
    systemctl: str
    units: tuple[str, ...]
    settle_s: float
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep

    def _ask(self, units: tuple[str, ...]) -> dict[str, Unit]:
        """Ask systemd about some units.

        Args:
            units: The units.

        Returns:
            dict[str, Unit]: Each one by name; empty when systemd did not answer.

        Raises:
            None
        """
        return read_units(self.run, self.systemctl, units, ANSWER_S)

    def running(self) -> dict[str, str] | None:
        """Return the units that run now, with the ID of each run.

        Args:
            None

        Returns:
            dict[str, str] | None: Run by name; ``None`` when systemd did not answer.

        Raises:
            None
        """
        found = self._ask(self.units)
        return {name: u.run for name, u in found.items() if u.state in UP} if found else None

    def clear_start_limits(self) -> None:
        """Set the start counter of every unit that is up to zero, so a restart is not refused.

        A unit that had failed keeps its state: cleared, it would look as if
        a person had stopped it, and the health check would fall silent.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        if up := self.running():
            self.run((self.systemctl, "reset-failed", *up), timeout=ANSWER_S)

    def stopped(self, before: Mapping[str, str]) -> tuple[str, ...]:
        """Wait until the units run steadily, and name those that do not.

        Args:
            before: The run of each unit that was up before the install. A
                unit that still has it was not restarted, so it runs the
                previous release.

        Returns:
            tuple[str, ...]: Each unit that is down once the settle time is
            over, with its state; empty when a new run of each was up for
            ``STEADY_S`` in a row.

        Raises:
            None
        """
        if not before:
            return ()
        start = steady_since = self.clock()
        while True:
            found = self._ask(tuple(before))
            down = tuple(f"{name} ({why})" for name, run in before.items()
                         if (why := _why_down(found.get(name), run)))  # fmt: skip
            now = self.clock()
            # A slow start has the unit's own time limit, and is not over yet.
            limit = START_S if any(unit.starting for unit in found.values()) else self.settle_s
            if down and now - start >= limit:
                return down
            if down:
                steady_since = now
            elif now - steady_since >= STEADY_S:
                return ()
            self.sleep(POLL_S)


def _why_down(unit: Unit | None, before: str) -> str | None:
    """Say why a unit does not count as running after an install.

    Args:
        unit: The unit now; ``None`` when systemd did not answer.
        before: The ID of its run before the install.

    Returns:
        str | None: Its state in words, or ``None`` when a new run of it is up.

    Raises:
        None
    """
    if unit is None:
        return "unknown"
    if unit.state not in UP:
        return f"failed, {unit.reason}" if unit.failed else unit.state
    return f"{unit.state}, but not restarted" if unit.run == before else None
