"""What the reads of ``ports.telemetry.changes`` return, and the rules they share (E.56).

Shared semantics that every backend reproduces (contract ``contract_changes``):

- Rows before the native horizon are expired and never read. A window's start
  is inclusive and its end is exclusive.
- **Traffic** is a sample whose rate in or out is above 0: the counters moved
  since the sample before it. A sample without a rate shows nothing.
- **An answer** is a ping result with at least one reply, or an SNMP result
  that is ``responding``, ``partial`` or ``error``; a loss is a ping result with
  none, or an SNMP ``timeout`` (E.2 row 4). A result in state ``unknown`` or
  ``skipped``, and one flagged ``NOT_ATTEMPTED`` or ``COLLECTOR_DEGRADED``, says
  nothing of the device and is left out (invariant 2).
- **A result in a maintenance** (``MAINTENANCE``) says whether the device answers,
  but its loss was planned: runs and marks carry ``planned``, and ``lossy`` counts
  no such loss.

Dependencies:
    vakr.domain: IDs, quality, and observation types.
    vakr.ports.telemetry.acceptance: The status record's mark.

Safety:
    Times, statuses and IDs only.

Example:
    >>> results = [(0, True, False), (60, True, False), (120, False, False)]
    >>> [tuple(r) for r in collapse(results, 150)]
    [(0, 60, True, False), (120, 120, False, False)]
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import NamedTuple

from vakr.domain.enums import ObservationType
from vakr.domain.errors import ValidationError
from vakr.domain.ids import DeviceId, InterfaceId
from vakr.domain.paging import MAX_INTERFACES
from vakr.domain.quality import Quality
from vakr.ports.telemetry.acceptance import StatusMark

MAX_SUBJECTS = MAX_INTERFACES
"""Ports or devices one call may name: every interface that one index holds (E.29)."""

SAYS_NOTHING = Quality.NOT_ATTEMPTED | Quality.COLLECTOR_DEGRADED
"""A result with one of these flags neither proves an answer nor a loss (E.56 #9)."""

REACH_KINDS = (ObservationType.ICMP, ObservationType.SNMP_DEVICE)
"""The results that say whether a device answers."""


class ReachRun(NamedTuple):
    """A stretch of results that all answered, or that were all lost. Immutable.

    Attributes:
        start_us: Its first result, epoch microseconds (UTC).
        end_us: Its last result.
        answered: Whether they answered.
        planned: Whether the device was in maintenance.
    """

    start_us: int
    end_us: int
    answered: bool
    planned: bool = False


class LossMark(NamedTuple):
    """The end of a device's answers. Immutable.

    Attributes:
        answered_us: The newest answer in the window, if there is one.
        lost_us: The first loss after it; the first of the window without an answer.
    """

    answered_us: int | None
    lost_us: int | None


class StatusLog(NamedTuple):
    """The status records of one port in a window. Immutable.

    Attributes:
        before: The newest record before the window, if one is kept.
        marks: The records of the window, oldest first.
    """

    before: StatusMark | None
    marks: tuple[StatusMark, ...]


class PollLosses(NamedTuple):
    """How many ping polls of a window lost a probe. Immutable.

    Attributes:
        measured: Polls whose result says something of the device (``unknown`` ones and
            those the collector could not make are left out).
        with_loss: Those that lost at least one probe.
        unanswered: Those that no probe answered.
    """

    measured: int
    with_loss: int
    unanswered: int


@dataclass(frozen=True, slots=True)
class LinkMarks:
    """What the store holds of the ports of one page. Immutable.

    Attributes:
        status: Each port's newest status record.
        answered_us: Each device's newest SNMP answer that carried data.
        interval_s: Each device's effective poll interval, from its newest poll: the default
            of the collector that made it, or the device's own, as they were then.
    """

    status: Mapping[InterfaceId, StatusMark]
    answered_us: Mapping[DeviceId, int]
    interval_s: Mapping[DeviceId, int]


def collapse(results: Iterable[tuple[int, bool, bool]], gap_us: int) -> tuple[ReachRun, ...]:
    """Join results into runs; a pause longer than ``gap_us`` ends a run.

    Args:
        results: ``(time, answered, planned)`` of one device, oldest first.
        gap_us: The longest pause inside one run, in microseconds.

    Returns:
        tuple[ReachRun, ...]: The runs, oldest first.

    Raises:
        None
    """
    runs: list[ReachRun] = []
    for at, answered, planned in results:
        last = runs[-1] if runs else None
        if last and last[2:] == (answered, planned) and at - last.end_us <= gap_us:
            runs[-1] = last._replace(end_us=at)
        else:
            runs.append(ReachRun(at, at, answered, planned))
    return tuple(runs)


def check_subjects(subjects: Sequence[object], kind: ObservationType | None = None) -> None:
    """Refuse a request that every backend must refuse (DB-004).

    Args:
        subjects: The ports or devices named.
        kind: The results a reachability read asks for, else ``None``.

    Returns:
        None

    Raises:
        ValidationError: For too many subjects, or results that say nothing of reachability.
    """
    if len(subjects) > MAX_SUBJECTS:
        raise ValidationError(f"at most {MAX_SUBJECTS} subjects in one read", field="subjects")
    if kind is not None and kind not in REACH_KINDS:
        raise ValidationError("reachability comes from ICMP or SNMP results", field="kind")
