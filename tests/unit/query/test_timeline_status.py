"""What the state timeline says of a port that has no samples (12.5, SNMP-006, Appendix E.82 #5).

The first test of this, with the lost data of a port that was up, is
``test_12_5_a_port_that_was_down_says_so_while_its_device_answered``. These
hold the edges: the start of the window, a maintenance, a new poll interval,
a port that vakr does not read, and a port that flaps for a week.

Dependencies:
    pytest; tests.unit.query.history_testkit.

Example:
    $ uv run pytest tests/unit/query/test_timeline_status.py
"""

from collections.abc import Iterable
from datetime import timedelta
from typing import Any

import pytest

from tests.contract import contract_samples as samples
from tests.unit.query.history_testkit import history, minutes, physical_fleet
from tests.unit.query.query_testkit import NOW, Fleet
from vakr.domain.enums import (
    IfAdminStatus,
    IfOperStatus,
    InterestClass,
    InterfaceLifecycle,
    SnmpState,
)
from vakr.domain.interfaces import Interface, InterfaceAnnotation
from vakr.domain.quality import Quality
from vakr.query import timeline_status
from vakr.query.history_limits import RangePreset
from vakr.query.history_requests import GraphRequest, TimeRange

MINUTE = timedelta(minutes=1)
UP: dict[str, Any] = {"admin_status": IfAdminStatus.UP, "oper_status": IfOperStatus.UP}


def record(fleet: Fleet, port: Interface, ago: float, oper: IfOperStatus) -> None:
    """Write a status record.

    Args:
        fleet: The fleet.
        port: The port.
        ago: Minutes before ``NOW``.
        oper: The state.

    Returns:
        None

    Raises:
        None
    """
    east = fleet.collectors["east"].id
    fleet.write(samples.status(port.device_id, port.id, east, NOW - ago * MINUTE, oper_status=oper))


def answers(fleet: Fleet, port: Interface, agos: Iterable[float], **fields: Any) -> None:
    """Write SNMP answers of the port's device.

    Args:
        fleet: The fleet.
        port: The port.
        agos: Minutes before ``NOW``, the oldest first.
        **fields: Fields of each answer.

    Returns:
        None

    Raises:
        None
    """
    east = fleet.collectors["east"].id
    fleet.write(*(samples.snmp(port.device_id, east, NOW - ago * MINUTE,
                               state=SnmpState.RESPONDING, **fields) for ago in agos))  # fmt: skip


def shown(
    fleet: Fleet, port: Interface, preset: RangePreset = RangePreset.H1
) -> list[tuple[float, str | None, int]]:
    """Read the timeline.

    Args:
        fleet: The fleet.
        port: The port.
        preset: The range.

    Returns:
        list[tuple[float, str | None, int]]: Each segment: its start in minutes before ``NOW``,
        its state and its samples.

    Raises:
        None
    """
    view = history(fleet).interface_timeline(port.id, GraphRequest(TimeRange(preset)))
    assert view is not None
    assert view.available
    return [(round((NOW - s.start) / MINUTE, 2), s.oper, s.samples) for s in view.segments]


@pytest.mark.parametrize(
    "fields",
    [
        {"annotation": InterfaceAnnotation(interest=InterestClass.IGNORED)},
        {"lifecycle": InterfaceLifecycle.RETIRED},
        {"if_index": None},
    ],
    ids=["ignored", "retired", "not found"],
)
def test_e56_4_a_port_that_is_not_read_gets_no_state_from_old_records(
    fields: dict[str, Any],
) -> None:
    """E.56 #4, E.82 #5, invariant 2: its last record says "down" for ever, and nobody knows.

    Args:
        fields: What keeps vakr from reading the port.

    Returns:
        None

    Raises:
        None
    """
    fleet, device, _ = physical_fleet()
    port = fleet.interface(device, "Gi0/0/2", **fields)
    record(fleet, port, 300, IfOperStatus.DOWN)
    answers(fleet, port, range(60, 0, -1))
    assert shown(fleet, port) == [(60, None, 0)]


def test_e82_a_port_down_for_the_whole_window_is_down_from_its_start() -> None:
    """E.82 #5: the first poll in the window comes 45 s after its start; the one before it counts.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, _, port = physical_fleet()
    record(fleet, port, 300, IfOperStatus.DOWN)
    answers(fleet, port, (n + 0.25 for n in range(62, -1, -1)))
    assert shown(fleet, port) == [(60, "down", 0)]


def test_e82_a_maintenance_is_no_pause_in_the_answers() -> None:
    """E.82 #5: a port stays down when a maintenance starts, with polls 0.6 s late from then on.

    A poll that is lost is a pause: the device said nothing for that minute.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, _, port = physical_fleet()
    record(fleet, port, 300, IfOperStatus.DOWN)
    answers(fleet, port, range(62, 30, -1))
    late = [n - 0.01 for n in range(30, 0, -1)]
    answers(fleet, port, late[:20], quality=Quality.MAINTENANCE)
    assert shown(fleet, port) == [(60, "down", 0), (9.99, None, 0)]
    answers(fleet, port, late[21:], quality=Quality.MAINTENANCE)
    assert shown(fleet, port) == [(60, "down", 0), (9.99, None, 0), (8.99, "down", 0)]


@pytest.mark.parametrize("oper", [IfOperStatus.UP, IfOperStatus.DOWN])
def test_e82_the_longest_interval_of_the_window_judges_its_gaps(oper: IfOperStatus) -> None:
    """E.82 #5, E.56: a device polled every 5 minutes, and every minute for the last hour.

    Args:
        oper: The state of its port all the time.

    Returns:
        None

    Raises:
        None
    """
    fleet, device, port = physical_fleet()
    east = fleet.collectors["east"].id
    agos = [*range(1445, 60, -5), *range(60, 0, -1)]
    fleet.write(*(samples.poll(device.id, east, NOW - ago * MINUTE,
                               effective_interval_s=300 if ago > 60 else 60)
                  for ago in agos))  # fmt: skip
    answers(fleet, port, agos)
    record(fleet, port, 3000, oper)
    if oper is IfOperStatus.UP:
        for ago in agos:
            minutes(fleet, port, range(ago, ago + 1), **UP)
    in_window = len(agos) - 1 if oper is IfOperStatus.UP else 0
    assert shown(fleet, port, RangePreset.H24) == [(1440, oper.name.lower(), in_window)]


def test_e82_the_records_of_a_port_that_flaps_are_worded_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """E.82 #5, 12.9: up and down at every second poll for 7 days, and each record is read once.

    A time would depend on the host. Going through the records again for each stretch took 56 s.

    Args:
        monkeypatch: Counts the records.

    Returns:
        None

    Raises:
        None
    """
    fleet, _, port = physical_fleet()
    week = range(7 * 1440, 0, -1)
    east = fleet.collectors["east"].id
    states = (IfOperStatus.DOWN, IfOperStatus.UP)
    fleet.write(*(samples.status(port.device_id, port.id, east, NOW - n * MINUTE,
                                 oper_status=states[n % 2]) for n in week))  # fmt: skip
    answers(fleet, port, week)
    minutes(fleet, port, week, skip=frozenset(week[::2]), **UP)
    worded: list[object] = []
    state = timeline_status._state

    def counted(mark: Any) -> tuple[str | None, str | None]:
        """Word a record, and count it.

        Args:
            mark: The record.

        Returns:
            tuple[str | None, str | None]: Its state.

        Raises:
            None
        """
        worded.append(mark)
        return state(mark)

    monkeypatch.setattr(timeline_status, "_state", counted)
    found = shown(fleet, port, RangePreset.D7)
    assert [s for _, s, _ in found[:4]] == ["up", "down", "up", "down"]
    assert len(found) == len(week) - 1  # the first sample counts from the start of the window
    assert len(worded) == len(week)
