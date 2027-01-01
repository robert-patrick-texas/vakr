"""Retire a collector and bring it back: the rules, the list, and the races (MPOS-012, E.89).

Dependencies:
    pytest; the fleet of the query tests.

Example:
    $ uv run pytest tests/unit/inventory/test_collector_retire.py
"""

from collections.abc import Callable, Collection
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
from vakr.domain.inventory import Device
from vakr.domain.paging import PageRequest
from vakr.inventory.apply import apply_inventory
from vakr.inventory.collector_list import CollectorStanding
from vakr.inventory.edits.collector_rules import CollectorRefusedError
from vakr.inventory.edits.collectors import CollectorEditor
from vakr.inventory.edits.device_bulk import DeviceBulkEditor
from vakr.inventory.edits.devices import DeviceEditor
from vakr.inventory.errors import InventoryError
from vakr.inventory.files import parse_inventory
from vakr.inventory.import_apply import apply_import
from vakr.inventory.import_file import parse_import
from vakr.inventory.model import FILE_OWNER
from vakr.inventory.reads import all_collectors, all_devices, expected_collectors
from vakr.inventory.validate import Checks
from vakr.inventory.writes import NOBODY_POLLS
from vakr.query.health_perf import last_reports

ON, PING, OFF = CollectorMode.ON, CollectorMode.PING, CollectorMode.OFF
CHECKS = Checks(None, "no credentials here")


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


class Early:
    """The repository of collectors, whose first list is from before a change."""

    def __init__(self, table: Any, answers: list[Any]) -> None:
        """Keep the repository.

        Args:
            table: The repository.
            answers: The lists of before; each one is given once.

        Returns:
            None

        Raises:
            None
        """
        self._table, self._answers = table, answers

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
        return replace(page, items=self._answers.pop()) if self._answers else page


def retired_meanwhile(fleet: Fleet) -> Any:
    """Retire West, and open units of work that read the collectors of before once.

    Before, East started Off too; an admin had to change that first.

    Args:
        fleet: The fleet.

    Returns:
        Any: Opens a unit of work.

    Raises:
        None
    """
    with fleet.uow() as uow:
        answers = [[replace(c, starts=OFF if c.name == "east" else ON)
                    for c in expected_collectors(uow)]]  # fmt: skip
    editor(fleet).retire(fleet.collectors["west"].id, version=1, actor="olga")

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
        uow.collectors = Early(uow.collectors, answers)
        return uow

    return opened


def by_rows(opened: Any, fleet: Fleet) -> None:
    """Turn East off for the device ``r1`` as the panel of ticked rows does.

    Args:
        opened: Opens units of work.
        fleet: The fleet.

    Returns:
        None

    Raises:
        InventoryError: If vakr refuses it.
    """
    with fleet.uow() as uow:
        device = uow.devices.get_by_name("r1")
    assert device is not None
    DeviceBulkEditor(opened, fleet.clock, lambda: CHECKS).set_collector(
        [device.id], "east", OFF, actor="olivia")  # fmt: skip


def by_csv(opened: Any, fleet: Fleet) -> None:
    """Turn East off for the device ``r1`` with an import.

    Args:
        opened: Opens units of work.
        fleet: The fleet.

    Returns:
        None

    Raises:
        InventoryError: If vakr refuses it.
    """
    rows = parse_import(b"name,collectors_off\nr1,east\n", "d.csv", None, "devices")
    apply_import(opened, rows, CHECKS, "root", fleet.clock)


def by_file(opened: Any, fleet: Fleet) -> None:
    """Add a device that is Off at East with ``inventory.toml``.

    Args:
        opened: Opens units of work.
        fleet: The fleet.

    Returns:
        None

    Raises:
        InventoryError: If vakr refuses it.
    """
    text = (b'config_version = 1\n[[devices]]\nname = "f1"\naddress = "192.0.2.51"\n'
            b'collectors_off = ["east"]\n')  # fmt: skip
    apply_inventory(opened, parse_inventory(text, "inventory.toml"), CHECKS, "root", fleet.clock)


def by_a_new_one(opened: Any, fleet: Fleet) -> None:
    """Add a device as the page and the API do; it gets the start modes.

    Args:
        opened: Opens units of work.
        fleet: The fleet.

    Returns:
        None

    Raises:
        InventoryError: If vakr refuses it.
    """
    values = {"name": "n1", "address": "192.0.2.50"}
    DeviceEditor(opened, fleet.clock, lambda: CHECKS).create(values, actor="olivia")


@pytest.mark.parametrize("change", [by_rows, by_csv, by_file, by_a_new_one])
def test_mpos012_a_choice_made_while_a_collector_is_retired_leaves_no_device_alone(
    change: Callable[[Any, Fleet], None],
) -> None:
    """MPOS-012, E.89 #3: each way read both collectors, and West was retired before it wrote.

    Args:
        change: The way.

    Returns:
        None

    Raises:
        None
    """
    fleet = network()
    with fleet.uow() as uow:
        before = all_devices(uow)
    with pytest.raises(InventoryError) as refused:
        change(retired_meanwhile(fleet), fleet)
    assert "turn a collector on for it first" in str(refused.value.issues)
    with fleet.uow() as uow:
        assert all_devices(uow) == before


def on_its_page(fleet: Fleet, device: Device, state: AdminState) -> None:
    """Set the state of a device on its page.

    Args:
        fleet: The fleet.
        device: The device.
        state: The state.

    Returns:
        None

    Raises:
        InventoryError: If vakr refuses it.
    """
    DeviceEditor(fleet.uow, fleet.clock, lambda: CHECKS).update(
        device.id, {"admin_state": state.value}, version=None, actor="olga")  # fmt: skip


def in_ticked_rows(fleet: Fleet, device: Device, state: AdminState) -> None:
    """Set the state of a device in the panel of ticked rows.

    Args:
        fleet: The fleet.
        device: The device.
        state: The state.

    Returns:
        None

    Raises:
        InventoryError: If vakr refuses it.
    """
    DeviceBulkEditor(fleet.uow, fleet.clock, lambda: CHECKS).set_state(
        [device.id], state, actor="olga")  # fmt: skip


def in_a_csv(fleet: Fleet, device: Device, state: AdminState) -> None:
    """Set the state of a device with an import.

    Args:
        fleet: The fleet.
        device: The device.
        state: The state.

    Returns:
        None

    Raises:
        InventoryError: If vakr refuses it.
    """
    text = f"name,admin_state\n{device.name},{state.value}\n".encode()
    apply_import(fleet.uow, parse_import(text, "d.csv", None, "devices"), CHECKS, "root",
                 fleet.clock)  # fmt: skip


@pytest.mark.parametrize("take_up", [on_its_page, in_ticked_rows, in_a_csv])
def test_mpos012_a_device_taken_up_again_needs_a_collector_first(
    take_up: Callable[[Fleet, Device, AdminState], None],
) -> None:
    """MPOS-012, E.89 #3: West alone polled it, and was retired while the device was retired too.

    Args:
        take_up: The way in which a person sets the state.

    Returns:
        None

    Raises:
        None
    """
    fleet = network()
    east, off = fleet.collectors["east"].id, chosen((), fleet.collectors["east"].id, OFF, NOW)
    device = fleet.device("old", poll_address="192.0.2.7", collector_choices=off,
                          own_admin_state=AdminState.RETIRED)  # fmt: skip
    editor(fleet).retire(fleet.collectors["west"].id, version=1, actor="olga")
    with pytest.raises(InventoryError) as refused:
        take_up(fleet, device, AdminState.ENABLED)
    (issue,) = refused.value.issues
    assert issue.path.endswith("admin_state")
    assert issue.reason == f"old: {NOBODY_POLLS}"
    take_up(fleet, device, AdminState.DISABLED)  # nobody is to poll it, so nothing is missing
    DeviceBulkEditor(fleet.uow, fleet.clock, lambda: CHECKS).set_collector(
        [device.id], "east", ON, actor="olga")  # fmt: skip
    take_up(fleet, device, AdminState.ENABLED)
    with fleet.uow() as uow:
        found = uow.devices.get(device.id)
    assert found is not None
    assert (found.admin_state, found.mode_at(east)) == (AdminState.ENABLED, ON)


def test_mpos012_what_hirdir_takes_up_again_is_named_by_its_state() -> None:
    """MPOS-012, META-020: a pull can't be refused, so the list says it; its note can be changed.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = network()
    off = chosen((), fleet.collectors["east"].id, OFF, NOW)
    editor(fleet).retire(fleet.collectors["west"].id, version=1, actor="olga")
    device = fleet.device("h1", poll_address="192.0.2.8", collector_choices=off)
    rows = {r.name: r for r in fleet.queries().device_list().rows}
    assert rows["h1"].status.label == "Unknown — Off at every collector"
    DeviceEditor(fleet.uow, fleet.clock, lambda: CHECKS).update(
        device.id, {"comment": "asked the site"}, version=None, actor="olga")  # fmt: skip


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
    assert (rows[west.id].since, rows[new.id].since) == (NOW - timedelta(hours=1), new.made_at)
    assert [rows[east.id].modes, rows[west.id].modes] == [{ON: 2}, {PING: 1, OFF: 1}]
    edit.retire(west.id, version=1, actor="olga")
    last = edit.rows()[-1]
    assert (last.collector.id, last.standing, last.since, last.reports, last.modes) == (
        west.id, "retired", NOW, False, None)  # fmt: skip
    fleet.health(position="west", ago=5)
    assert edit.rows()[-1].reports
    with fleet.uow() as uow:
        assert len(all_collectors(uow)) == 3
