"""The state of a port while it was not up, for its timeline (12.5, E.35, E.82).

vakr samples only the ports that are up (SNMP-006), so the samples of a port that
went down simply stop. What it was then stands in the status records of Stage 1:
one for each change, which holds until the next one. It holds only while the device
answers SNMP (E.56 #4): a device that is silent says nothing of its ports, and
that stretch stays without a state (invariant 2). So does a stretch in which
the port was up and no sample was stored, because that is lost data.

Dependencies:
    vakr.logic.link_state: The words of a port.
    vakr.ports.telemetry.changes: The status records, and when a device answered.

Safety:
    Read-only. Bounded by the window of the timeline, at most 7 days. When a device
    answered is read only for a port that a record says was not up.

Example:
    >>> status_word(IfOperStatus.LOWER_LAYER_DOWN)
    'lower-layer-down'
"""

from collections.abc import Sequence
from datetime import timedelta
from itertools import groupby, pairwise
from typing import cast

from vakr.domain.enums import IfAdminStatus, IfOperStatus, ObservationType
from vakr.domain.ids import CollectorId, DeviceId, InterfaceId
from vakr.domain.series import TimeWindow
from vakr.domain.timestamps import from_epoch_us, to_epoch_us
from vakr.logic.link_state import LinkWord, word_of
from vakr.ports.telemetry import TelemetryBackend
from vakr.ports.telemetry.acceptance import StatusMark
from vakr.ports.telemetry.change_marks import ReachRun
from vakr.ports.telemetry.changes import ChangeBackend
from vakr.query.history_limits import GAP_FACTOR
from vakr.query.interface_status import int_status
from vakr.query.latency_views import StateSegment

type State = tuple[str | None, str | None]
"""The words of ``ifAdminStatus`` and ``ifOperStatus``; ``None`` where nothing is known."""


def status_word(value: IfAdminStatus | IfOperStatus | None) -> str | None:
    """Return the IF-MIB status as a word, such as ``lower-layer-down``.

    Args:
        value: The status, if read.

    Returns:
        str | None: The word, or ``None`` when not read.

    Raises:
        None
    """
    return None if value is None else value.name.lower().replace("_", "-")


def _state(mark: StatusMark | None) -> State:
    """Return what a status record says of a port that has no sample.

    Args:
        mark: The newest record, if there is one.

    Returns:
        State: Both words of a port that was not up. Nothing for one that was up: its
        samples are lost, and the state does not explain that.

    Raises:
        None
    """
    if mark is None:
        return None, None
    admin = int_status(IfAdminStatus, mark.admin_status)
    oper = int_status(IfOperStatus, mark.oper_status)
    if word_of(admin, oper) in (LinkWord.UP, LinkWord.UNKNOWN):
        return None, None
    return status_word(admin), status_word(oper)


def _told(
    blank: StateSegment, marks: Sequence[StatusMark], runs: Sequence[ReachRun], step: timedelta
) -> list[StateSegment]:
    """Split a stretch without samples by what the port was.

    A record and an answer are read a little before or after the sample of the same poll. So a time
    within half an interval of an end of the stretch counts as that end.

    Args:
        blank: The stretch.
        marks: The port's records, oldest first.
        runs: When the device answered SNMP.
        step: The poll interval.

    Returns:
        list[StateSegment]: Segments that cover the stretch, without samples.

    Raises:
        None
    """
    start, end = to_epoch_us(blank.start), to_epoch_us(blank.end)
    every = step // timedelta(microseconds=1)

    def near(at: int) -> int:
        """Move a time that is close to an end of the stretch onto it.

        Args:
            at: Epoch microseconds.

        Returns:
            int: The end, or the same time.

        Raises:
            None
        """
        return next((e for e in (start, end) if abs(at - e) <= every // 2), at)

    changes = [(near(m.ts_us), _state(m)) for m in marks]
    answers = [(near(r.start_us), near(r.end_us + every)) for r in runs if r.answered]
    cuts = {start, end, *(at for at, _ in changes), *(at for run in answers for at in run)}
    known: list[tuple[int, State]] = []
    for at in sorted(c for c in cuts if start <= c < end):
        heard = any(a <= at < b for a, b in answers)
        state = next((s for t, s in reversed(changes) if t <= at), (None, None))
        known.append((at, state if heard else (None, None)))
    firsts = [(next(group)[0], state) for state, group in groupby(known, key=lambda k: k[1])]
    return [StateSegment(from_epoch_us(at), from_epoch_us(until), *state, 0)
            for (at, state), (until, _) in pairwise([*firsts, (end, (None, None))])]  # fmt: skip


def with_records(
    backend: TelemetryBackend, found: tuple[StateSegment, ...], interface_id: InterfaceId,
    device_id: DeviceId, collector_id: CollectorId, window: TimeWindow, interval_s: float,
) -> tuple[StateSegment, ...]:  # fmt: skip
    """Say what a port was where it has no sample.

    Args:
        backend: The telemetry view.
        found: The segments that the samples give.
        interface_id: The port.
        device_id: Its device.
        collector_id: The collector.
        window: The window.
        interval_s: The effective poll interval.

    Returns:
        tuple[StateSegment, ...]: The segments; a stretch in which the port was not up has its
        state and no samples.

    Raises:
        StorageError: If the store cannot be read.
    """
    if all(s.samples for s in found):
        return found
    changes = cast(ChangeBackend, backend).changes
    log = changes.status_log(collector_id, [interface_id], window).get(interface_id)
    marks = [m for m in (log.before, *log.marks) if m] if log else []
    if all(_state(m) == (None, None) for m in marks):
        return found
    gap_us = int(GAP_FACTOR * interval_s * 1_000_000)
    runs = changes.reach_runs(ObservationType.SNMP_DEVICE, collector_id, [device_id], window,
                              gap_us).get(device_id, ())  # fmt: skip
    step = timedelta(seconds=interval_s)
    return tuple(part for s in found
                 for part in ([s] if s.samples else _told(s, marks, runs, step)))  # fmt: skip
