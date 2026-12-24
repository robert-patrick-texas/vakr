"""When a device went down and came back, from what each collector saw (E.56 #9, MPOS-007).

Each collector's results come as runs of answers and of losses. A run counts
from its first result until its last one is stale: for that long, the
collector knows. The device is down while at least one source knows something
and none of them gets an answer. So one collector that lost its own uplink
takes no device down while the other still reaches it, and a collector that
stopped neither confirms an outage nor hides one.

A change is a turn from one known state to the other. While nobody knows
anything there is no turn, and the first known state is no turn either.

Dependencies:
    vakr.ports.telemetry.change_marks: The runs.

Safety:
    Pure.

Example:
    >>> east = [ReachRun(0, 60, True), ReachRun(120, 180, False), ReachRun(240, 300, True)]
    >>> [tuple(t) for t in turns([east], hold_us=150, until_us=400)]
    [(120, True, None, (0,)), (240, False, 120, (0,))]
"""

import itertools
from collections.abc import Sequence
from typing import NamedTuple

from vakr.ports.telemetry.change_marks import ReachRun


class Turn(NamedTuple):
    """A device or a port went down, or came back. Immutable.

    Attributes:
        at_us: When, epoch microseconds (UTC).
        down: ``True`` when it went down.
        since_us: For one that came back: when it had gone down, if that is known.
        knew: The sources that knew something of it then, by their number.
    """

    at_us: int
    down: bool
    since_us: int | None
    knew: tuple[int, ...] = ()


def _steps(source: int, runs: Sequence[ReachRun], hold_us: int) -> list[tuple[int, int, bool]]:
    """Return the times at which one source learns or forgets something.

    Args:
        source: The source's number.
        runs: Its runs, oldest first.
        hold_us: How long a result counts.

    Returns:
        list[tuple[int, int, bool]]: Time, source, and whether it knows something from then on.

    Raises:
        None
    """
    steps = []
    for n, run in enumerate(runs):
        steps.append((run.start_us, source, True))
        until = run.end_us + hold_us
        if n + 1 == len(runs) or runs[n + 1].start_us > until:
            steps.append((until, source, False))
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
    answers = {(n, run.start_us): run.answered for n, runs in enumerate(sources) for run in runs}
    steps = sorted(s for n, runs in enumerate(sources) for s in _steps(n, runs, hold_us))
    known: dict[int, bool] = {}
    state: bool | None = None
    went_down: int | None = None
    found = []
    for at, group in itertools.groupby(steps, key=lambda s: s[0]):
        if at > until_us:
            break
        for _, source, knows in group:
            if knows:
                known[source] = answers[source, at]
            else:
                known.pop(source, None)
        if not known:
            continue
        down = not any(known.values())
        if state is not None and down is not state:
            found.append(Turn(at, down, None if down else went_down, tuple(sorted(known))))
            went_down = at if down else None
        state = down
    return tuple(found)
