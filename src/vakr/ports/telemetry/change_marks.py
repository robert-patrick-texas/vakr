"""What the reads of ``ports.telemetry.changes`` return, and the rules they share (E.56).

Shared semantics that every backend reproduces (contract ``contract_changes``):

- Rows before the native horizon are expired and never read. A window's start
  is inclusive and its end is exclusive.
- **Traffic** is a sample whose rate in or out is above 0: the counters moved
  since the sample before it. A sample without a rate shows nothing.
- **An answer** is a ping result with at least one reply, or an SNMP result
  that is ``responding``, ``partial`` or ``error``; a loss is a ping result with
  none, or an SNMP ``timeout`` (E.2 row 4). A result in state ``unknown`` or
  ``skipped``, and one flagged ``NOT_ATTEMPTED``, ``COLLECTOR_DEGRADED`` or
  ``MAINTENANCE``, says nothing of the device and is left out (invariant 2).

Dependencies:
    vakr.domain: IDs, quality, and observation types.
    vakr.ports.telemetry.acceptance: The status record's mark.

Safety:
    Times, statuses and IDs only.

Example:
    >>> [tuple(run) for run in collapse([(0, True), (60, True), (120, False)], 150)]
    [(0, 60, True), (120, 120, False)]
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import NamedTuple

from vakr.domain.enums import ObservationType
from vakr.domain.errors import ValidationError
from vakr.domain.ids import DeviceId, InterfaceId
from vakr.domain.quality import Quality
from vakr.ports.telemetry.acceptance import StatusMark

MAX_SUBJECTS = 20_000
"""Ports or devices one call may name: every interface that one index holds (E.29)."""

SAYS_NOTHING = Quality.NOT_ATTEMPTED | Quality.COLLECTOR_DEGRADED | Quality.MAINTENANCE
"""A result with one of these flags neither proves an answer nor a loss (E.56 #9)."""

REACH_KINDS = (ObservationType.ICMP, ObservationType.SNMP_DEVICE)
"""The results that say whether a device answers."""


class ReachRun(NamedTuple):
    """A stretch of results that all answered, or that were all lost. Immutable.

    Attributes:
        start_us: Its first result, epoch microseconds (UTC).
        end_us: Its last result.
        answered: Whether they answered.
    """

    start_us: int
    end_us: int
    answered: bool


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
        traffic_us: Each port's newest sample with traffic, epoch microseconds.
        answered_us: Each device's newest SNMP answer that carried data.
        interval_s: Each device's effective poll interval, from its newest poll: a policy
            may have set it, so only the poll's record knows it.
    """

    status: Mapping[InterfaceId, StatusMark]
    traffic_us: Mapping[InterfaceId, int]
    answered_us: Mapping[DeviceId, int]
    interval_s: Mapping[DeviceId, int]


def collapse(results: Iterable[tuple[int, bool]], gap_us: int) -> tuple[ReachRun, ...]:
    """Join results into runs; a pause longer than ``gap_us`` ends a run.

    Args:
        results: ``(time, answered)`` pairs of one device, oldest first.
        gap_us: The longest pause inside one run, in microseconds.

    Returns:
        tuple[ReachRun, ...]: The runs, oldest first.

    Raises:
        None
    """
    runs: list[ReachRun] = []
    start = end = 0
    state: bool | None = None
    for at, answered in results:
        if state is not None and answered is state and at - end <= gap_us:
            end = at
            continue
        if state is not None:
            runs.append(ReachRun(start, end, state))
        start, end, state = at, at, answered
    if state is not None:
        runs.append(ReachRun(start, end, state))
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
