"""Retire a collector and bring it back: the rules, the list, and the races (MPOS-012, E.89).

Dependencies:
    pytest; the fleet of the query tests.

Example:
    $ uv run pytest tests/unit/inventory/test_collector_retire.py
"""

from collections.abc import Collection
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from functools import partial
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from tests.contract import contract_samples as s
from tests.unit.query.query_testkit import NOW, Fleet
from vakr.domain.catalog import Collector
from vakr.domain.collector_choice import CollectorMode, chosen
from vakr.domain.collector_retirement import name_before, restored, retired
from vakr.domain.enums import AdminState
from vakr.domain.errors import ConflictError, NotFoundError, StorageError, ValidationError
from vakr.domain.ids import CollectorId, new_id
from vakr.domain.paging import PageRequest
from vakr.inventory.collector_list import CollectorStanding
from vakr.inventory.edits.collector_rules import CollectorRefusedError
from vakr.inventory.edits.collectors import CollectorEditor
from vakr.inventory.edits.device_bulk import DeviceBulkEditor
from vakr.inventory.errors import InventoryError
from vakr.inventory.model import FILE_OWNER
from vakr.inventory.reads import all_collectors, expected_collectors
from vakr.inventory.validate import Checks
from vakr.query.health_perf import last_reports

ON, PING, OFF = CollectorMode.ON, CollectorMode.PING, CollectorMode.OFF


def network(**modes: CollectorMode) -> Fleet:
    """Build the node East, and West, which last reported an hour ago, with one device ``r1``.

    Args:
        **modes: What was chosen for a position at ``r1``.

    Returns:
        Fleet: The fleet.

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    fleet.health(position="east")
    fleet.health(position="west", ago=3600)
    picked = ()
    for position, mode in modes.items():
        picked = chosen(picked, fleet.collectors[position].id, mode, NOW)
    fleet.device("r1", collector_choices=picked)
    return fleet


def editor(fleet: Fleet, *, own: str = "east", **options: Any) -> CollectorEditor:
    """Return the editor of one node.

    Args:
        fleet: The fleet.
        own: The position of the node.
        **options: ``zone``, or another ``reported``.

    Returns:
        CollectorEditor: The editor.

    Raises:
        None
    """
    reported = options.pop("reported", partial(last_reports, fleet.telemetry))
    mine = (fleet.collectors[own].id,)
    return CollectorEditor(fleet.uow, fleet.clock, reported, lambda: mine, **options)


def living(fleet: Fleet) -> list[str]:
    """Return the names of the collectors in use.

    Args:
        fleet: The fleet.

    Returns:
        list[str]: The names.

    Raises:
        None
    """
    with fleet.uow() as uow:
        return [c.name for c in expected_collectors(uow)]


def test_mpos012_the_name_has_the_day_and_a_second_one_a_number() -> None:
    """MPOS-012: each retired collector has a name of its own, and gets its old one back.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    west, day = s.collector("west", position="site-b"), date(2027, 1, 1)
    first = retired(west, NOW, day, ())
    second = retired(s.collector("west"), NOW, day, {first.name})
    third = retired(s.collector("west"), NOW, day, {first.name, second.name})
    assert [c.name for c in (first, second, third)] == [
        "west (retired 2027-01-01)",
        "west (retired 2027-01-01, 2)",
        "west (retired 2027-01-01, 3)",
    ]
    assert [name_before(c) for c in (west, first, second, third)] == ["west"] * 4
    assert (first.position, first.enabled, first.retired_at) == ("site-b", False, NOW)
    assert restored(first) == west
    with pytest.raises(ValidationError, match="not enabled"):
        replace(first, enabled=True)
    assert [c.counted_at(NOW - timedelta(seconds=1)) for c in (west, first)] == [True, True]
    assert [c.counted_at(NOW) for c in (west, first)] == [True, False]


def test_mpos012_retire_frees_the_name_and_restore_brings_back_the_choices() -> None:
    """MPOS-012, SEC-018: what was chosen waits; the day is that of the master time zone.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = network(west=PING)
    west = fleet.collectors["west"]
    fleet.clock.set_utc(datetime(2027, 1, 1, 3, tzinfo=UTC))  # still New Year's Eve in Chicago
    edit = editor(fleet, zone=ZoneInfo("America/Chicago"))
    gone = edit.retire(west.id, version=1, actor="olga", request_id="r-1").collector
    assert (gone.name, gone.version) == ("west (retired 2026-12-31)", 2)
    assert living(fleet) == ["east"]
    with pytest.raises(CollectorRefusedError, match="retired already"):
        edit.retire(west.id, version=2, actor="olga")
    back = edit.restore(west.id, version=2, actor="olga").collector
    assert (back.name, back.enabled, back.retired_at) == ("west", True, None)
    with pytest.raises(CollectorRefusedError, match="west is not retired"):
        edit.restore(west.id, version=3, actor="olga")
    with fleet.uow() as uow:
        (device,) = uow.devices.list_page(PageRequest()).items
        events = uow.audit.list_page(PageRequest()).items
    assert device.mode_at(west.id) is PING
    assert sorted((e.action, e.actor, e.object_id) for e in events) == [
        ("collector.restore", "olga", west.id), ("collector.retire", "olga", west.id)]  # fmt: skip


def test_mpos012_a_restore_needs_the_old_name() -> None:
    """MPOS-012: while the node that was built in its place has the name, a restore says so.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = network()
    old, edit = fleet.collectors["west"], editor(fleet)
    edit.retire(old.id, version=1, actor="olga")
    new = fleet.add("collectors", s.collector("west"))
    with pytest.raises(CollectorRefusedError, match="has the name west now; retire that one first"):
        edit.restore(old.id, version=2, actor="olga")
    edit.retire(new.id, version=1, actor="olga")
    assert edit.restore(old.id, version=2, actor="olga").collector.name == "west"


def test_mpos012_what_is_refused_and_what_to_do_first() -> None:
    """MPOS-012, MPOS-006: the own one, one that reports, one whose reports can't be read.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = network()
    east, west = fleet.collectors["east"], fleet.collectors["west"]
    with pytest.raises(CollectorRefusedError, match="a node can't retire its own"):
        editor(fleet).retire(east.id, version=1, actor="olga")
    with pytest.raises(CollectorRefusedError, match=r"stop it first .*then wait 10 minutes"):
        editor(fleet, own="west").retire(east.id, version=1, actor="olga")

    def closed(_: Collection[CollectorId]) -> dict[CollectorId, datetime]:
        """Fail as a telemetry store that is not there.

        Args:
            _: The collectors.

        Returns:
            dict[CollectorId, datetime]: Never.

        Raises:
            StorageError: Always.
        """
        raise StorageError("no telemetry database yet", retryable=False)

    with pytest.raises(CollectorRefusedError, match=r"may still poll: .*no telemetry database"):
        editor(fleet, reported=closed).retire(west.id, version=1, actor="olga")
    assert {r.standing for r in editor(fleet, reported=closed).rows()} == {
        CollectorStanding.UNKNOWN
    }
    with pytest.raises(NotFoundError):
        editor(fleet).retire(CollectorId(new_id(CollectorId)), version=1, actor="olga")
    with pytest.raises(ConflictError):
        editor(fleet).retire(west.id, version=7, actor="olga")
    assert living(fleet) == ["east", "west"]


def test_mpos012_no_device_is_left_without_a_collector() -> None:
    """MPOS-012: the count, ten names, and a command that works; a refusal changes nothing.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = network()
    east, west = fleet.collectors["east"], fleet.collectors["west"]
    off = chosen((), east.id, OFF, NOW)
    for n in range(12):
        fleet.device(f"b{n:02}", poll_address=f"198.51.100.{n + 1}", collector_choices=off)
    fleet.device("gone", poll_address="198.51.100.40", collector_choices=off,
                 own_admin_state=AdminState.RETIRED)  # fmt: skip
    with pytest.raises(CollectorRefusedError) as refused:
        editor(fleet).retire(west.id, version=1, actor="olga")
    ten = [f"b{n:02}" for n in range(10)]
    assert str(refused.value) == (
        f"without west no collector would poll 12 devices: {', '.join(ten)} and 2 more; first turn "
        f"another collector on for them, such as `sudo vakr device collector east on "
        f"{' '.join(ten)}`")  # fmt: skip
    with fleet.uow() as uow:
        assert uow.collectors.get(west.id) == west
        assert not uow.audit.list_page(PageRequest()).items
    filed = network()
    off = chosen((), filed.collectors["east"].id, OFF, NOW)
    filed.device("f1", poll_address="192.0.2.9", collector_choices=off, managed_by=FILE_OWNER)
    with pytest.raises(CollectorRefusedError) as refused:  # the command would be refused there
        editor(filed).retire(filed.collectors["west"].id, version=1, actor="olga")
    assert str(refused.value) == (
        "without west no collector would poll 1 device: f1; inventory.toml decides for 1 of them: "
        "change it there")  # fmt: skip
    alone = Fleet(("west",))
    alone.device("r1")
    edit = CollectorEditor(alone.uow, alone.clock, lambda _: {}, tuple)
    with pytest.raises(CollectorRefusedError, match="1 device: r1; vakr has no other collector"):
        edit.retire(alone.collectors["west"].id, version=1, actor="olga")


def test_mpos012_a_choice_made_while_a_collector_is_retired_leaves_no_device_alone() -> None:
    """MPOS-012: the choice read both collectors, and West was retired before it was written.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = network()
    with fleet.uow() as uow:
        (device,) = uow.devices.list_page(PageRequest()).items
        both = expected_collectors(uow)
    editor(fleet).retire(fleet.collectors["west"].id, version=1, actor="olga")
    answers = [both]

    class Early:
        """The repository of collectors, whose first list is from before the change."""

        def __init__(self, table: Any) -> None:
            """Keep the repository.

            Args:
                table: The repository.

            Returns:
                None

            Raises:
                None
            """
            self._table = table

        def list_page(self, *args: Any) -> Any:
            """Return a list of collectors.

            Args:
                *args: As the repository's.

            Returns:
                Any: The old list once, then the repository's.

            Raises:
                None
            """
            page = self._table.list_page(*args)
            return replace(page, items=answers.pop()) if answers else page

    def opened() -> Any:
        """Open a unit of work that reads the collectors too early.

        Args:
            None

        Returns:
            Any: The unit of work.

        Raises:
            None
        """
        uow: Any = fleet.uow()
        uow.collectors = Early(uow.collectors)
        return uow

    bulk = DeviceBulkEditor(opened, fleet.clock, lambda: Checks(None, "no credentials here"))
    with pytest.raises(InventoryError) as refused:
        bulk.set_collector([device.id], "east", OFF, actor="olivia")
    assert "Off at every collector" in str(refused.value.issues)
    with fleet.uow() as uow:
        assert uow.devices.get(device.id) == device


def test_mpos012_the_list_says_what_each_one_does_and_how_many_it_polls() -> None:
    """MPOS-012, E.89: a disabled device is polled by nobody; a retired collector may still run.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = network(west=PING)
    east, west = fleet.collectors["east"], fleet.collectors["west"]
    fleet.device("r2", poll_address="192.0.2.2", collector_choices=chosen((), west.id, OFF, NOW))
    fleet.device("r3", poll_address="192.0.2.3", own_admin_state=AdminState.DISABLED)
    new: Collector = fleet.add("collectors", s.collector("north"))
    edit = editor(fleet)
    rows = {r.collector.id: r for r in edit.rows()}
    assert [(rows[c.id].standing, rows[c.id].own) for c in (east, west, new)] == [
        ("polls", True), ("silent", False), ("waits", False)]  # fmt: skip
    assert (rows[west.id].since, rows[new.id].since) == (NOW - timedelta(hours=1), None)
    assert [rows[east.id].modes, rows[west.id].modes] == [{ON: 2}, {PING: 1, OFF: 1}]
    edit.retire(west.id, version=1, actor="olga")
    last = edit.rows()[-1]
    assert (last.collector.id, last.standing, last.since, last.reports, last.modes) == (
        west.id, "retired", NOW, False, None)  # fmt: skip
    fleet.health(position="west", ago=5)
    assert edit.rows()[-1].reports
    with fleet.uow() as uow:
        assert len(all_collectors(uow)) == 3
