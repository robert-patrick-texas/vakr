"""How a person sets which collector polls a device (MPOS-009, E.88).

Through the service: one collector's mode for many devices, which leaves the
other collector alone; Off everywhere refused; who decides for a device of a
file and of hirdir. Through ``inventory.toml`` and a CSV file: the two lists,
a collector that vakr does not know yet, and an export that plans as no
changes. Addresses are RFC 5737 documentation addresses.

Dependencies:
    pytest; tests.unit.query.query_testkit; vakr.inventory.

Example:
    $ uv run pytest tests/unit/inventory/test_collector_setting.py
"""

import csv
import io
from dataclasses import replace
from typing import Any

import pytest

from tests.unit.query.query_testkit import Fleet
from vakr.domain.collector_choice import CollectorMode
from vakr.domain.enums import AdminState
from vakr.domain.errors import OwnershipError, ValidationError
from vakr.domain.inventory import API_MANAGED, Device
from vakr.domain.paging import PageRequest
from vakr.domain.source import HIRDIR
from vakr.inventory.apply import apply_inventory
from vakr.inventory.edits.device_bulk import DeviceBulkEditor
from vakr.inventory.edits.devices import DeviceEditor
from vakr.inventory.edits.ownership import FileManagedError
from vakr.inventory.errors import InventoryError
from vakr.inventory.export_csv import export_csv
from vakr.inventory.export_data import load_export
from vakr.inventory.export_render import export_toml
from vakr.inventory.files import parse_inventory
from vakr.inventory.import_apply import apply_import
from vakr.inventory.import_file import parse_import
from vakr.inventory.model import FILE_OWNER
from vakr.inventory.render import plan_dict, plan_lines
from vakr.inventory.validate import Checks

CHECKS = Checks(frozenset({"network-v2c"}))
ON, PING, OFF = CollectorMode.ON, CollectorMode.PING, CollectorMode.OFF
FILE = """
[[devices]]
name = "edge1"
address = "192.0.2.1"
credential = "network-v2c"
"""


def modes(fleet: Fleet, name: str) -> dict[str, CollectorMode]:
    """Read a device's mode at each collector.

    Args:
        fleet: The stores.
        name: The device.

    Returns:
        dict[str, CollectorMode]: By the collector's name.

    Raises:
        None
    """
    with fleet.uow() as uow:
        device = uow.devices.get_by_name(name)
    assert device is not None
    return {position: device.mode_at(c.id) for position, c in fleet.collectors.items()}


def editor(fleet: Fleet) -> DeviceBulkEditor:
    """Build the bulk editor over a fleet.

    Args:
        fleet: The stores.

    Returns:
        DeviceBulkEditor: The editor.

    Raises:
        None
    """
    return DeviceBulkEditor(fleet.uow, fleet.clock, lambda: CHECKS)


def ours(fleet: Fleet, name: str, last: int, **fields: object) -> Device:
    """Store a device with a credential.

    Args:
        fleet: The stores.
        name: Its name.
        last: The last part of its address.
        **fields: More fields.

    Returns:
        Device: The device.

    Raises:
        None
    """
    return fleet.device(name, poll_address=f"192.0.2.{last}", credential_ref="network-v2c",
                        **fields)  # fmt: skip


def apply(fleet: Fleet, extra: str) -> list[str]:
    """Apply ``FILE`` with more lines on its one device.

    Args:
        fleet: The stores.
        extra: Keys of the device.

    Returns:
        list[str]: The plan as text.

    Raises:
        InventoryError: If the file has problems.
    """
    inv = parse_inventory((FILE + extra).encode(), "inventory.toml")
    return plan_lines(apply_inventory(fleet.uow, inv, CHECKS, "cli:netops", fleet.clock)[0])


def test_mpos009_a_change_for_west_leaves_east_alone() -> None:
    """MPOS-009, SEC-018, E.88 #1: many devices at once; one audit event for each that changed.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    a, b = ours(fleet, "a", 1), ours(fleet, "b", 2)
    edit = editor(fleet)
    assert edit.set_collector([a.id], "east", PING, actor="olivia").changed == (a.id,)
    done = edit.set_collector([a.id, b.id], "West", OFF, actor="olivia")
    assert (done.changed, done.unchanged) == ((a.id, b.id), ())
    assert modes(fleet, "a") == {"east": PING, "west": OFF}
    assert modes(fleet, "b") == {"east": ON, "west": OFF}
    again = edit.set_collector([a.id, b.id], str(fleet.collectors["west"].id), OFF, actor="olivia")
    assert (again.changed, again.unchanged) == ((), (a.id, b.id))
    back = edit.set_collector([a.id], "west", ON, actor="olivia")
    assert (back.changed, modes(fleet, "a")) == ((a.id,), {"east": PING, "west": ON})
    with fleet.uow() as uow:
        events = [e.summary for e in uow.audit.list_page(PageRequest(50)).items]
        stored = uow.devices.get(a.id)
    assert sorted(events) == [
        "a: collectors_off: [west] -> none", "a: collectors_off: none -> [west]",
        "a: collectors_ping_only: none -> [east]", "b: collectors_off: none -> [west]",
    ]  # fmt: skip
    assert stored is not None
    west = stored.choice_at(fleet.collectors["west"].id)
    assert west is not None  # the time of On after Off is kept, for the reports
    assert west.since == fleet.clock.now_utc()


def test_e88_a_bulk_change_reads_the_collectors_once() -> None:
    """E.88 #1: the reads of the collectors don't grow with the number of devices.

    The choice reads them once more after its writes: one may be retired meanwhile (E.89).

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    ids = [ours(fleet, f"d{n}", n).id for n in range(1, 21)]
    reads: list[str] = []

    class Counted:
        """The repository of collectors, which notes each call."""

        def __init__(self, table: object) -> None:
            """Keep the repository.

            Args:
                table: The repository.

            Returns:
                None

            Raises:
                None
            """
            self._table = table

        def __getattr__(self, name: str) -> object:
            """Note a call, and give the repository's own method.

            Args:
                name: The method.

            Returns:
                object: The method.

            Raises:
                AttributeError: If there is no such method.
            """
            reads.append(name)
            return getattr(self._table, name)

    def opened() -> Any:
        """Open a unit of work whose reads of collectors are counted.

        Args:
            None

        Returns:
            Any: The unit of work.

        Raises:
            None
        """
        uow: Any = fleet.uow()
        uow.collectors = Counted(uow.collectors)
        return uow

    edit = DeviceBulkEditor(opened, fleet.clock, lambda: CHECKS)
    assert len(edit.set_collector(ids, "west", OFF, actor="olivia").changed) == 20
    assert reads == ["list_page", "list_page"]
    edit.set_state(ids, AdminState.MAINTENANCE, actor="olivia")
    assert reads == ["list_page", "list_page", "list_page"]


def test_mpos009_off_everywhere_and_an_unknown_collector_are_refused() -> None:
    """MPOS-009, E.88 #2: nothing changes, and the message says what to do.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    a, b = ours(fleet, "a", 1), ours(fleet, "b", 2)
    edit = editor(fleet)
    edit.set_collector([b.id], "east", OFF, actor="olivia")
    with pytest.raises(InventoryError) as refused:
        edit.set_collector([a.id, b.id], "west", OFF, actor="olivia")
    why = "Off at every collector; use Disabled to stop polling"
    assert [(i.path, i.reason) for i in refused.value.issues] == [
        ("devices[1].collectors_off", why)
    ]
    assert modes(fleet, "a") == {"east": ON, "west": ON}
    with pytest.raises(ValidationError, match="no collector 'north'; vakr knows east, west") as no:
        edit.set_collector([a.id], "north", OFF, actor="olivia")
    assert no.value.field == "collector"


def test_mpos009_a_collector_that_does_not_poll_is_left_out() -> None:
    """E.83 #4, E.88 #3: a record that is not enabled is no choice, and its own choice stays.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    old = fleet.collectors["west"]
    device = ours(fleet, "a", 1)
    edit = editor(fleet)
    edit.set_collector([device.id], "west", OFF, actor="olivia")
    with fleet.uow() as uow:
        uow.collectors.update(replace(old, enabled=False), writer=old.managed_by)
        uow.commit()
    new = fleet.add("collectors", replace(old, id=type(old.id)(int=old.id.int + 1), name="west-2"))
    fleet.collectors["west-2"] = new
    assert edit.set_collector([device.id], "west", PING, actor="olivia").changed == (device.id,)
    assert modes(fleet, "a") == {"east": ON, "west": OFF, "west-2": PING}
    edit.set_collector([device.id], "west-2", OFF, actor="olivia")
    with pytest.raises(InventoryError, match="Off at every collector"):
        edit.set_collector([device.id], "east", OFF, actor="olivia")


def test_mpos009_the_file_decides_for_its_devices_and_vakr_for_those_of_hirdir() -> None:
    """ADR-042 #3, META-008, META-020: a refusal names the file; another edit keeps the choice.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    filed = ours(fleet, "f", 1, managed_by=FILE_OWNER)
    theirs = ours(fleet, "h", 2, managed_by=HIRDIR)
    edit = editor(fleet)
    with pytest.raises(FileManagedError, match=r"managed by inventory\.toml") as refused:
        edit.set_collector([theirs.id, filed.id], "west", OFF, actor="olivia")
    assert refused.value.fields == ("devices[1]",)
    edit.set_collector([theirs.id], "west", OFF, actor="olivia")
    one = DeviceEditor(fleet.uow, fleet.clock, lambda: CHECKS)
    record = one.update(theirs.id, {"comment": "lab"}, version=None, actor="alice")
    assert record.stored.collectors_off == ("west",)
    assert modes(fleet, "h") == {"east": ON, "west": OFF}
    with pytest.raises(InventoryError, match="not an editable field"):
        one.update(theirs.id, {"collectors_off": []}, version=None, actor="alice")
    around = replace(filed, collector_choices=record.stored.device.collector_choices)
    with fleet.uow() as uow, pytest.raises(OwnershipError):  # no way around the service
        uow.devices.update(around, writer=API_MANAGED)


def test_e88_a_device_of_hirdir_at_a_retired_site_still_takes_a_bulk_change() -> None:
    """E.43: hirdir decides the site, so its retirement refuses no other change of the device.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    gone = fleet.site("dal1", "DAL1")
    device = ours(fleet, "h", 1, managed_by=HIRDIR, site_id=gone.id)
    with fleet.uow() as uow:
        uow.sites.update(replace(gone, retired=True), writer=gone.managed_by)
        uow.commit()
    assert editor(fleet).set_collector([device.id], "west", OFF, actor="o").changed == (device.id,)


def test_mpos009_inventory_toml_decides_both_lists() -> None:
    """MPOS-009, CFG-011, E.88 #4: by name or position; the same file again changes nothing.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    assert apply(fleet, 'collectors_off = ["West"]\n')[0] == "inventory.toml: 1 create"
    assert modes(fleet, "edge1") == {"east": ON, "west": OFF}
    assert apply(fleet, 'collectors_off = ["west"]\n') == ["inventory.toml: no changes"]
    assert apply(fleet, 'collectors_ping_only = ["west"]\n')[1] == (
        "  update device edge1: collectors_off: [west] -> none; "
        "collectors_ping_only: none -> [west]")  # fmt: skip
    assert modes(fleet, "edge1") == {"east": ON, "west": PING}
    apply(fleet, "")
    assert modes(fleet, "edge1") == {"east": ON, "west": ON}
    for extra, why in (
        ('collectors_off = ["east", "west"]\n', "Off at every collector; use Disabled"),
        ('collectors_off = ["west"]\ncollectors_ping_only = ["WEST"]\n', "west: in collectors_off"),
        ('collectors_off = [""]\n', "each name must be 1-255 characters"),
    ):
        with pytest.raises(InventoryError, match=why):
            apply(fleet, extra)


def test_mpos009_a_choice_for_a_collector_that_is_not_there_yet_waits() -> None:
    """E.88 #5: the rest of the device is applied; the choice comes with the next apply.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    extra = 'collectors_off = ["west"]\n'
    lines = apply(fleet, extra)
    assert lines == [
        "inventory.toml: 1 create", "  create device edge1: 192.0.2.1",
        "waiting (1 collector choice not applied yet):",
        "  edge1: collectors_off: no collector 'west'; vakr knows east; give its name, because a "
        "position can change",
    ]  # fmt: skip
    inv = parse_inventory((FILE + extra).encode(), "inventory.toml")
    plan, _ = apply_inventory(fleet.uow, inv, CHECKS, "cli:netops", fleet.clock)
    assert plan.summary == "no changes"
    assert plan_dict(plan)["waiting"] == [
        {"device": "edge1", "ifname": None, "interface_id": None,
         "reason": "collectors_off: no collector 'west'; vakr knows east; give its name, because "
                   "a position can change"}]  # fmt: skip
    west = Fleet(("west",)).collectors["west"]
    fleet.collectors["west"] = fleet.add("collectors", west)
    assert apply(fleet, extra)[1] == "  update device edge1: collectors_off: none -> [west]"
    assert modes(fleet, "edge1") == {"east": ON, "west": OFF}


@pytest.mark.parametrize("why", ["no collector 'wset'", "the position of 2 collectors"])
def test_mpos009_while_a_choice_waits_the_device_keeps_the_ones_it_has(why: str) -> None:
    """E.88 #5: a mistyped name, or a position that two collectors have now, turns nothing On.

    Args:
        why: Why the text names no collector.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    first = 'collectors_off = ["west"]\ncollectors_ping_only = ["east"]\n'
    apply(fleet, first)
    west = fleet.collectors["west"]
    if "wset" in why:
        lines = apply(fleet, 'collectors_off = ["wset"]\n')
    else:
        with fleet.uow() as uow:  # no collector has the name "west" any more, and two its position
            uow.collectors.update(replace(west, name="poller2"), writer=west.managed_by)
            uow.commit()
        fleet.add("collectors", replace(west, id=type(west.id)(int=west.id.int + 1), name="p3"))
        lines = apply(fleet, first)
    assert lines[:2] == [
        "inventory.toml: no changes",
        "waiting (1 collector choice not applied yet):",
    ]
    assert why in lines[2]
    assert modes(fleet, "edge1") == {"east": PING, "west": OFF}


def test_mpos009_off_everywhere_names_the_mistyped_collector_too() -> None:
    """E.88 #5: West keeps its Off while "wset" waits, so the refusal says what is mistyped.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    apply(fleet, 'collectors_off = ["west"]\n')
    with pytest.raises(InventoryError) as refused:
        apply(fleet, 'collectors_off = ["east"]\ncollectors_ping_only = ["wset"]\n')
    off, mistyped = refused.value.issues
    assert "use Disabled" in off.reason
    assert mistyped.reason.startswith("no collector 'wset'; vakr knows")
    assert modes(fleet, "edge1") == {"east": ON, "west": OFF}


def test_mpos009_a_collector_that_the_file_names_changes_while_another_waits() -> None:
    """E.88 #5: what the file says of a known collector counts; only the rest stays.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    apply(fleet, 'collectors_off = ["west"]\ncollectors_ping_only = ["east"]\n')
    lines = apply(fleet, 'collectors_off = ["wset"]\ncollectors_ping_only = ["west"]\n')
    assert lines[1] == ("  update device edge1: collectors_off: [west] -> none; "
                        "collectors_ping_only: [east] -> [east, west]")  # fmt: skip
    assert modes(fleet, "edge1") == {"east": PING, "west": PING}


def imported(fleet: Fleet, text: str) -> str:
    """Import a CSV of devices.

    Args:
        fleet: The stores.
        text: The CSV.

    Returns:
        str: The plan's summary and changes, in one text.

    Raises:
        InventoryError: If the import has problems.
    """
    imp = parse_import(text.encode(), "devices.csv", "csv", "devices")
    plan, _ = apply_import(fleet.uow, imp, CHECKS, "cli:netops", fleet.clock)
    return "\n".join(plan_lines(plan))


def test_mpos009_a_csv_row_changes_only_the_lists_that_it_gives() -> None:
    """MPOS-009, E.38, E.88 #6: a collector that one list takes leaves the other list.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    row = "name,address,credential,collectors_ping_only\nr1,192.0.2.1,network-v2c,west\n"
    assert "1 create" in imported(fleet, row)
    assert modes(fleet, "r1") == {"east": ON, "west": PING}
    assert imported(fleet, "name,address\nr1,192.0.2.1\n") == "devices.csv: no changes"
    moved = imported(fleet, "name,address,collectors_off\nr1,192.0.2.1,west\n")
    assert moved.endswith("update device r1: collectors_off: none -> [west]; "
                          "collectors_ping_only: [west] -> none")  # fmt: skip
    assert modes(fleet, "r1") == {"east": ON, "west": OFF}
    for cell, why in (("north", "no collector 'north'"), ("east;west", "Off at every collector")):
        with pytest.raises(InventoryError, match=f"row 2, column collectors_off: {why}"):
            imported(fleet, f"name,address,collectors_off\nr1,192.0.2.1,{cell}\n")
    imported(fleet, "name,address,collectors_off\nr1,192.0.2.1,\n")
    assert modes(fleet, "r1") == {"east": ON, "west": ON}


@pytest.mark.parametrize("kind", ["toml", "csv"])
def test_mpos009_an_export_with_choices_plans_as_no_changes(kind: str) -> None:
    """META-010, E.38, E.88 #6: both lists go out by name and come back the same.

    Args:
        kind: The format.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    device = ours(fleet, "a", 1)
    editor(fleet).set_collector([device.id], "west", OFF, actor="olivia")
    editor(fleet).set_collector([device.id], "east", PING, actor="olivia")
    with fleet.uow() as uow:
        found = load_export(uow, "all")
    text = export_toml(found, None) if kind == "toml" else export_csv(found, "devices")
    if kind == "toml":
        assert 'collectors_off = ["west"]\ncollectors_ping_only = ["east"]\n' in text
    else:
        (row,) = csv.DictReader(io.StringIO(text))
        assert (row["collectors_off"], row["collectors_ping_only"]) == ("west", "east")
    imp = parse_import(text.encode(), f"x.{kind}", kind, "devices" if kind == "csv" else None)
    plan, _ = apply_import(fleet.uow, imp, CHECKS, "cli:netops", fleet.clock)
    assert plan.summary == "no changes"
