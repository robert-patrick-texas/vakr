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
    answered is read only for a port that a record says was not up. The records and the
    answers are gone through once, whatever the number of stretches: a port that flaps has
    thousands of each.

Example:
    >>> status_word(IfOperStatus.LOWER_LAYER_DOWN)
    'lower-layer-down'
"""

from bisect import bisect_left, bisect_right
from collections.abc import Sequence
from datetime import timedelta
from itertools import groupby, pairwise
from operator import itemgetter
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

UNSAID: State = (None, None)
"""The state of a stretch of which nobody knows what the port was."""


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


def _state(mark: StatusMark) -> State:
    """Return what a status record says of a port that has no sample.

    Args:
        mark: The record.

    Returns:
        State: Both words of a port that was not up. Nothing for one that was up: its
        samples are lost, and the state does not explain that.

    Raises:
        None
    """
    admin = int_status(IfAdminStatus, mark.admin_status)
    oper = int_status(IfOperStatus, mark.oper_status)
    if word_of(admin, oper) in (LinkWord.UP, LinkWord.UNKNOWN):
        return UNSAID
    return status_word(admin), status_word(oper)


def _heard(runs: Sequence[ReachRun], every: int, gap_us: int) -> list[tuple[int, int]]:
    """Return when the device answered, each answer counting for one interval.

    A run ends where a maintenance starts or ends, too. That is no pause in the answers, so
    such runs are one stretch here.

    Args:
        runs: The device's runs, oldest first.
        every: The poll interval, in microseconds.
        gap_us: The longest pause between two answers of one stretch.

    Returns:
        list[tuple[int, int]]: Start and end of each stretch, oldest first.

    Raises:
        None
    """
    heard: list[tuple[int, int]] = []
    for run in (r for r in runs if r.answered):
        joins = heard and run.start_us + every - heard[-1][1] <= gap_us
        heard.append((heard.pop()[0] if joins else run.start_us, run.end_us + every))
    return heard


def _known(
    said: Sequence[tuple[int, State]], heard: Sequence[tuple[int, int]]
) -> list[tuple[int, State]]:
    """Return what is known of the port, from each time at which that changes.

    Args:
        said: What each record says, with its time, oldest first.
        heard: When the device answered, oldest first.

    Returns:
        list[tuple[int, State]]: The changes, oldest first; no two in a row are equal.

    Raises:
        None
    """
    found: list[tuple[int, State]] = []
    for at in sorted({at for at, _ in said} | {at for stretch in heard for at in stretch}):
        record = bisect_right(said, at, key=itemgetter(0))
        answer = bisect_right(heard, at, key=itemgetter(0))
        holds = record and answer and at < heard[answer - 1][1]
        found.append((at, said[record - 1][1] if holds else UNSAID))
    return [next(group) for _, group in groupby(found, key=itemgetter(1))]


def _told(blank: StateSegment, known: Sequence[tuple[int, State]], half: int) -> list[StateSegment]:
    """Split a stretch without samples by what the port was.

    A record and an answer are read a little before or after the sample of the same poll. So a
    change within half an interval of an end of the stretch counts as that end.

    Args:
        blank: The stretch.
        known: What is known of the port, from each time at which that changes.
        half: Half the poll interval, in microseconds.

    Returns:
        list[StateSegment]: Segments that cover the stretch, without samples.

    Raises:
        None
    """
    start, end = to_epoch_us(blank.start), to_epoch_us(blank.end)
    first = bisect_right(known, start + half, key=itemgetter(0))
    after = bisect_left(known, end - half, key=itemgetter(0))
    parts = [(start, known[first - 1][1] if first else UNSAID), *known[first:after], (end, UNSAID)]
    return [StateSegment(from_epoch_us(at), from_epoch_us(until), *state, 0)
            for (at, state), (until, _) in pairwise(parts)]  # fmt: skip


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
    said = [(m.ts_us, _state(m)) for m in (log.before, *log.marks) if m] if log else []
    if all(state == UNSAID for _, state in said):
        return found
    every = int(interval_s * 1_000_000)
    gap_us = int(GAP_FACTOR * every)
    # The answer before the window still counts at its start.
    asked = TimeWindow(window.start - timedelta(microseconds=gap_us), window.end)
    runs = changes.reach_runs(ObservationType.SNMP_DEVICE, collector_id, [device_id], asked,
                              gap_us).get(device_id, ())  # fmt: skip
    known = _known(said, _heard(runs, every, gap_us))
    return tuple(part for s in found
                 for part in ([s] if s.samples else _told(s, known, every // 2)))  # fmt: skip
