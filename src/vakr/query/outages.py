"""When a device went down and came back, from what each collector saw (E.56 #9, MPOS-007).

Each collector's results come as runs of answers and of losses. A run counts
from its first result until its last one is stale: for that long, the
collector knows. The device is down while at least one source knows something
and none of them gets an answer. So one collector that lost its own uplink
takes no device down while the other still reaches it, and a collector that
stopped neither confirms an outage nor hides one.

One answer proves that a device is up. A loss proves nothing alone, so three
rules keep one source from speaking for all of them:

- After a silence, the first source to speak may be the one with the trouble.
  A loss counts only when every source has spoken, or when one threshold has
  passed since the first of them did.
- When the last source that got an answer falls silent, the device is down
  only if another source loses a result after that.
- A turn after a silence was found and not seen, so it has no exact time.

A turn in a maintenance was planned, so it is left out. A device that is still
down when the maintenance ends is reported then.

Dependencies:
    vakr.ports.telemetry.change_marks: The runs.

Safety:
    Pure.

Example:
    >>> east = [ReachRun(0, 60, True), ReachRun(120, 180, False), ReachRun(240, 300, True)]
    >>> [(t.at_us, t.down, t.since_us) for t in turns([east], hold_us=150, until_us=400)]
    [(120, True, None), (240, False, 120)]
"""

import itertools
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import NamedTuple

from vakr.ports.telemetry.change_marks import ReachRun


class Seen(StrEnum):
    """How a turn became known."""

    LIVE = "live"  # there was a reading shortly before it and one after it
    FOUND = "found"  # nobody had a reading for some time before it
    AFTER_WORK = "after_work"  # it went down in a maintenance and was still down after it


class Turn(NamedTuple):
    """A device or a port went down, or came back. Immutable.

    Attributes:
        at_us: When, epoch microseconds (UTC); for one that was ``FOUND``, when it was found.
        down: ``True`` when it went down.
        since_us: When it had gone down, if someone saw that: for one that came back, and
            for one that is still down after a maintenance.
        knew: The sources that knew something of it then, by their number.
        how: How it became known.
    """

    at_us: int
    down: bool
    since_us: int | None
    knew: tuple[int, ...] = ()
    how: Seen = Seen.LIVE


@dataclass(slots=True)
class _Merge:
    """What is known of one device while the time goes on.

    Attributes:
        sources: How many sources have a result of it at all.
        hold_us: How long a result counts.
        known: The run that each source is in, for those that know something.
        down: Its state; ``None`` before the first one is certain.
        since: When it went down, if someone saw that.
        planned: It went down in a maintenance, so no turn was given.
        silent: Nobody knew anything before the reading that came last.
        opened: The first reading after a silence, until its state is certain.
    """

    sources: int
    hold_us: int
    known: dict[int, ReachRun] = field(default_factory=dict)
    down: bool | None = None
    since: int | None = None
    planned: bool = False
    silent: bool = True
    opened: int | None = None

    def judge(self, at: int) -> Turn | None:
        """Judge the device at one time, after the sources' news of that time.

        Args:
            at: The time, epoch microseconds.

        Returns:
            Turn | None: Its turn, if it made one that is worth a word.

        Raises:
            None
        """
        if not self.known:
            self.silent, self.opened = True, None
            return None
        if self.silent and self.opened is None:
            self.opened = at
        down = not any(run.answered for run in self.known.values())
        if down and not self._certain(at):
            return None
        first, self.silent, self.opened = self.opened, False, None
        when = first if down and first is not None else at
        return self._turn(when, down, found=first is not None)

    def _certain(self, at: int) -> bool:
        """Tell whether losses alone prove that the device is down.

        Args:
            at: The time.

        Returns:
            bool: ``False`` while another source may still speak for it.

        Raises:
            None
        """
        if all(run.end_us < at for run in self.known.values()):
            return False  # an older loss only: nobody asked since the last answer went stale
        if self.opened is None:
            return True
        return len(self.known) == self.sources or at - self.opened >= self.hold_us

    def _turn(self, at: int, down: bool, *, found: bool) -> Turn | None:
        """Take the new state, and give the turn that leads to it.

        Args:
            at: When.
            down: The new state.
            found: Nobody had a reading shortly before.

        Returns:
            Turn | None: ``None`` for no change, for the first state, and for a planned turn.

        Raises:
            None
        """
        work = any(run.planned for run in self.known.values())
        knew = tuple(sorted(self.known))
        how = Seen.FOUND if found else Seen.LIVE
        before, self.down = self.down, down
        if down and before:
            if not self.planned or work:
                return None
            self.planned = False
            return Turn(at, True, self.since, knew, Seen.AFTER_WORK)
        if down:
            self.since, self.planned = None if found else at, work
            return None if before is None or work else Turn(at, True, None, knew, how)
        since, told = self.since, not self.planned
        self.since, self.planned = None, False
        return Turn(at, False, since, knew, how) if before and told else None


def _steps(
    source: int, runs: Sequence[ReachRun], hold_us: int
) -> list[tuple[int, int, ReachRun | None]]:
    """Return the times at which one source's news may change the state.

    Args:
        source: The source's number.
        runs: Its runs, oldest first.
        hold_us: How long a result counts.

    Returns:
        list[tuple[int, int, ReachRun | None]]: Time, source, and the run that it is in from
        then on; ``None`` when it knows nothing any more. A run that still counts one
        threshold after its start is named again, because a silence may end there.

    Raises:
        None
    """
    steps: list[tuple[int, int, ReachRun | None]] = []
    for n, run in enumerate(runs):
        steps.append((run.start_us, source, run))
        until = run.end_us + hold_us
        following = runs[n + 1].start_us if n + 1 < len(runs) else None
        if following is None or following > until:
            steps.append((until, source, None))
        if run.end_us > run.start_us and (following is None or run.start_us + hold_us < following):
            steps.append((run.start_us + hold_us, source, run))
    return steps


def turns(sources: Sequence[Sequence[ReachRun]], hold_us: int, until_us: int) -> tuple[Turn, ...]:
    """Merge what every source saw of one device into its turns.

    Args:
        sources: The runs of each source: a collector's pings, or its SNMP results.
        hold_us: How long a result counts, in microseconds (E.3).
        until_us: The time of the view; nothing later has happened yet.

    Returns:
        tuple[Turn, ...]: The turns, oldest first.

    Raises:
        None
    """
    steps = sorted((s for n, runs in enumerate(sources) for s in _steps(n, runs, hold_us)),
                   key=lambda s: s[:2])  # fmt: skip
    merge = _Merge(len(sources), hold_us)
    found = []
    for at, group in itertools.groupby(steps, key=lambda s: s[0]):
        if at > until_us:
            break
        for _, source, run in group:
            if run is None:
                merge.known.pop(source, None)
            else:
                merge.known[source] = run
        if (turn := merge.judge(at)) is not None:
            found.append(turn)
    return tuple(found)
