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
    wait is bounded: the settle time, then ``STEADY_S``.

Example:
    >>> from vakr.lifecycle.update.process import RunResult
    >>> said = RunResult(0, "Id=a.service\nActiveState=active\n")
    >>> up = Services(lambda argv, **_: said, "systemctl", ("a.service",), 30)
    >>> up.running()
    ('a.service',)
"""

import time
from collections.abc import Callable
from dataclasses import dataclass

from vakr.lifecycle.update.process import Runner
from vakr.lifecycle.update.units import read_units

STEADY_S = 5.0
"""Seconds in a row that a service must be up, so one that starts and dies is seen (E.14)."""
POLL_S = 1.0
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

    def _states(self, units: tuple[str, ...]) -> dict[str, str]:
        """Ask systemd for the state of some units.

        Args:
            units: The units.

        Returns:
            dict[str, str]: Such as ``active``, or ``failed, exit code 78``;
            empty when systemd did not answer.

        Raises:
            None
        """
        found = read_units(self.run, self.systemctl, units, ANSWER_S)
        return {name: f"failed, {unit.reason}" if unit.failed else unit.state
                for name, unit in found.items()}  # fmt: skip

    def running(self) -> tuple[str, ...]:
        """Return the units that run now.

        Args:
            None

        Returns:
            tuple[str, ...]: Their names.

        Raises:
            None
        """
        states = self._states(self.units)
        return tuple(unit for unit in self.units if states.get(unit) in UP)

    def clear_start_limits(self) -> None:
        """Set the start counter of every unit to zero, so the next restart is not refused.

        The result does not matter: systemd answers with an error for a unit
        that it has not loaded, and that one has no counter.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        self.run((self.systemctl, "reset-failed", *self.units), timeout=ANSWER_S)

    def stopped(self, units: tuple[str, ...]) -> tuple[str, ...]:
        """Wait until the units run steadily, and name those that do not.

        Args:
            units: The units that ran before the install.

        Returns:
            tuple[str, ...]: Each unit that is down once the settle time is
            over, with its state; empty when all of them were up for
            ``STEADY_S`` in a row.

        Raises:
            None
        """
        if not units:
            return ()
        start = steady_since = self.clock()
        while True:
            states = self._states(units)
            down = tuple(f"{u} ({states.get(u, 'unknown')})" for u in units
                         if states.get(u) not in UP)  # fmt: skip
            now = self.clock()
            if down and now - start >= self.settle_s:
                return down
            if down:
                steady_since = now
            elif now - steady_since >= STEADY_S:
                return ()
            self.sleep(POLL_S)
