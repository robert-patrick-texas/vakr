"""Add the second collector, its start mode, and the token of one built again (MPOS-013, E.90).

Dependencies:
    pytest; the fleet of the query tests, and the helpers of the retiring.

Example:
    $ uv run pytest tests/unit/inventory/test_collector_add.py
"""

from dataclasses import replace
from datetime import timedelta
from functools import partial
from typing import Any

import pytest

from tests.contract import contract_samples as s
from tests.unit.inventory.source_small import device as bundled
from tests.unit.inventory.source_small import doc
from tests.unit.inventory.source_worlds import World
from tests.unit.inventory.test_collector_retire import editor, living, network
from tests.unit.query.query_testkit import Fleet
from vakr.auth.collector_tokens import retired_holder
from vakr.auth.replication_tokens import ReplicationTokenService
from vakr.domain.collector_choice import CollectorMode
from vakr.domain.enums import AdminState
from vakr.domain.errors import ConflictError, ValidationError
from vakr.domain.paging import PageRequest
from vakr.inventory.apply import apply_inventory
from vakr.inventory.edits.collector_add import AddedCollector, CollectorAdder, NewCollector
from vakr.inventory.edits.collector_rules import CollectorRefusedError
from vakr.inventory.edits.device_bulk import DeviceBulkEditor
from vakr.inventory.edits.devices import DeviceEditor
from vakr.inventory.export_csv import export_csv
from vakr.inventory.export_data import load_export
from vakr.inventory.export_render import export_toml
from vakr.inventory.files import parse_inventory
from vakr.inventory.import_apply import apply_import
from vakr.inventory.import_file import parse_import
from vakr.inventory.model import FILE_OWNER
from vakr.inventory.reads import all_devices
from vakr.inventory.validate import Checks
from vakr.query.health_perf import last_reports

ON, PING, OFF = CollectorMode.ON, CollectorMode.PING, CollectorMode.OFF
CHECKS = Checks(None, "no credentials here")


def adder(fleet: Fleet, *, own: str | None = "east") -> CollectorAdder:
    """Return what adds a collector on one node.

    Args:
        fleet: The fleet.
        own: The position of the node; ``None`` before its collector ran.

    Returns:
        CollectorAdder: The adder.

    Raises:
        None
    """
    mine = () if own is None else (fleet.collectors[own].id,)
    return CollectorAdder(fleet.uow, fleet.clock, partial(last_reports, fleet.telemetry),
                          lambda: mine, tokens(fleet))  # fmt: skip


def tokens(fleet: Fleet) -> ReplicationTokenService:
    """Return the token service of the node.

    Args:
        fleet: The fleet.

    Returns:
        ReplicationTokenService: The service.

    Raises:
        None
    """
    return ReplicationTokenService(fleet.uow, fleet.clock)


def alone() -> Fleet:
    """Build the node East alone, which polls.

    Args:
        None

    Returns:
        Fleet: The fleet.

    Raises:
        None
    """
    fleet = Fleet(("east",))
    fleet.health()
    return fleet


def added(fleet: Fleet, name: str = "west", **asked: Any) -> AddedCollector:
    """Add a collector, and keep it in the fleet's table.

    Args:
        fleet: The fleet.
        name: Its name.
        **asked: Fields of ``NewCollector``.

    Returns:
        AddedCollector: What was added.

    Raises:
        None
    """
    done = adder(fleet).add(NewCollector(name, **asked), actor="root")
    fleet.collectors[name] = done.collector
    return done


def modes(fleet: Fleet, collector: str = "west") -> dict[str, CollectorMode]:
    """Return what each device has for one collector.

    Args:
        fleet: The fleet.
        collector: The collector.

    Returns:
        dict[str, CollectorMode]: By device.

    Raises:
        None
    """
    with fleet.uow() as uow:
        return {d.name: d.mode_at(fleet.collectors[collector].id) for d in all_devices(uow)}


@pytest.mark.parametrize("starts", [None, PING, OFF])
def test_mpos013_each_device_of_today_gets_the_start_mode(starts: CollectorMode | None) -> None:
    """MPOS-013, E.90 #1: retired ones and those of the file too; On writes no device at all.

    Args:
        starts: The start mode asked for.

    Returns:
        None

    Raises:
        None
    """
    fleet = alone()
    fleet.device("r1")
    fleet.device("f1", poll_address="192.0.2.2", managed_by=FILE_OWNER)
    fleet.device("old", poll_address="192.0.2.3", own_admin_state=AdminState.RETIRED)
    with fleet.uow() as uow:
        before = all_devices(uow)
    done = added(fleet, starts=starts, position="site-b")
    assert (done.collector.position, done.own.name) == ("site-b", "east")
    assert set(modes(fleet).values()) == {starts or ON}
    with fleet.uow() as uow:
        after = all_devices(uow)
        actions = [e.action for e in uow.audit.list_page(PageRequest()).items]
    if starts is None:
        assert (after, done.devices) == (before, 0)
    else:
        assert done.devices == 3
        assert [d.version for d in after] == [d.version + 1 for d in before]
        # What East saw of them is still right, so no reading grows old by it.
        assert [d.updated_at for d in after] == [d.updated_at for d in before]
    assert sorted(actions) == ["collector.add", "replication.token_create"]
    found = tokens(fleet).validate(done.token.token)
    assert found is not None
    assert (found.label, done.revoked) == ("west", None)


def test_mpos013_what_is_refused_leaves_nothing() -> None:
    """MPOS-013, E.90 #6: two positions, this node's name and position, and who still reports.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = network()
    held = tokens(fleet).create("west", actor="root").record
    fleet.health(position="west", ago=60)
    for asked, why in (
        (
            NewCollector("north"),
            "two positions, and west has the second; first run `sudo vakr coll",
        ),
        (NewCollector("east"), "east is the collector of this node"),
        (NewCollector("west"), "west reported in the last 10 minutes; stop it first"),
        (NewCollector("west", starts=OFF), "west is there already, and keeps its position"),
    ):
        with pytest.raises(CollectorRefusedError, match=why):
            adder(fleet).add(asked, actor="root")
    single = alone()
    with pytest.raises(CollectorRefusedError, match="position east is this node's"):
        adder(single).add(NewCollector("west", "East"), actor="root")
    with pytest.raises(CollectorRefusedError, match="own collector has not run yet"):
        adder(single, own=None).add(NewCollector("west"), actor="root")
    with pytest.raises(ValidationError, match="lifetime"):
        adder(single).add(NewCollector("west", lifetime=timedelta(days=9_999)), actor="root")
    for one, names, left in ((fleet, ["east", "west"], (held,)), (single, ["east"], ())):
        assert living(one) == names
        assert tokens(one).tokens() == left


def test_mpos013_a_lost_node_gets_a_new_token_and_keeps_its_choices() -> None:
    """MPOS-013, E.90 #5: the same ID; its old token ends, and one with another label does not.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = network(west=PING)
    service = tokens(fleet)
    old, other = (service.create(label, actor="root") for label in ("west", "site-b"))
    done = added(fleet)
    assert (done.devices, done.collector.id) == (None, fleet.collectors["west"].id)
    assert done.revoked is not None
    assert done.revoked.id == old.record.id
    assert modes(fleet) == {"r1": PING}
    found = [service.validate(t.token) for t in (old, other, done.token)]
    assert [f and f.label for f in found] == [None, "site-b", "west"]


def test_mpos013_a_start_mode_is_for_devices_that_come_later() -> None:
    """MPOS-013, E.90 #2: the page and the API add a device with it; those of today keep theirs.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = network()
    west, edit = fleet.collectors["west"], editor(fleet)
    fleet.device("f1", poll_address="192.0.2.2", managed_by=FILE_OWNER)
    done = edit.start(west.id, PING, version=1, actor="olga")
    assert (done.collector.starts, done.collector.version) == (PING, 2)
    assert "the next apply changes up to 1 device, those that name west in no list" in done.notes[1]
    with pytest.raises(ConflictError):
        edit.start(west.id, OFF, version=1, actor="olga")
    made = DeviceEditor(fleet.uow, fleet.clock, lambda: CHECKS).create(
        {"name": "r9", "address": "192.0.2.9"}, actor="olga")  # fmt: skip
    assert "collectors_ping_only: none -> [west]" in made.changes
    assert modes(fleet) == {"r1": ON, "f1": ON, "r9": PING}
    edit.start(west.id, OFF, version=2, actor="olga")
    with pytest.raises(CollectorRefusedError, match=r"west starts Off too.*start west on"):
        edit.start(fleet.collectors["east"].id, OFF, version=1, actor="olga")
    with fleet.uow() as uow:
        assert uow.collectors.get(fleet.collectors["east"].id) == fleet.collectors["east"]


def toml(extra: str = "") -> Any:
    """Parse an ``inventory.toml`` with two devices.

    Args:
        extra: Lines of the second one.

    Returns:
        Any: The file.

    Raises:
        None
    """
    text = ('config_version = 1\n[[devices]]\nname = "a"\naddress = "192.0.2.21"\n'
            f'[[devices]]\nname = "b"\naddress = "192.0.2.22"\n{extra}')  # fmt: skip
    return parse_inventory(text.encode(), "inventory.toml")


def test_mpos013_the_file_gives_the_start_mode_and_collectors_on_overrules_it() -> None:
    """MPOS-013, E.90 #3: at each apply; an export and an apply of it change nothing.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = network()
    west = fleet.collectors["west"]

    def apply(inv: Any) -> list[str]:
        """Apply a file.

        Args:
            inv: The file.

        Returns:
            list[str]: The details of each change.

        Raises:
            None
        """
        plan, _ = apply_inventory(fleet.uow, inv, CHECKS, "root", fleet.clock)
        return ["; ".join(c.details) for c in plan.changes if c.kind == "device"]

    apply(toml())
    assert apply(toml()) == []  # every start On: nothing to say
    editor(fleet).start(west.id, OFF, version=1, actor="olga")
    assert apply(toml('collectors_on = ["West"]\n')) == ["collectors_off: none -> [west]"]
    assert modes(fleet) == {"r1": ON, "a": OFF, "b": ON}
    with fleet.uow() as uow:
        text = export_toml(load_export(uow, "file"), None)
    assert text.count('collectors_on = ["west"]') == 1
    assert apply(parse_inventory(text.encode(), "inventory.toml")) == []
    assert apply(toml()) == ["collectors_off: none -> [west]"]


def test_mpos013_an_import_adds_with_the_start_mode_and_changes_only_what_it_gives() -> None:
    """MPOS-013, E.90 #3: CSV: a new row, ``collectors_on``, a row that says nothing, a round trip.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = network()

    def load(text: str) -> list[str]:
        """Import a CSV of devices.

        Args:
            text: The CSV.

        Returns:
            list[str]: The details of each change.

        Raises:
            None
        """
        found = parse_import(text.encode(), "d.csv", None, "devices")
        plan, _ = apply_import(fleet.uow, found, CHECKS, "root", fleet.clock)
        return ["; ".join(c.details) for c in plan.changes]

    def exported() -> str:
        """Export the devices as CSV.

        Args:
            None

        Returns:
            str: The text.

        Raises:
            None
        """
        with fleet.uow() as uow:
            return export_csv(load_export(uow, "api"), "devices")

    assert "collectors_on" not in exported()  # every start On: the file of before
    editor(fleet).start(fleet.collectors["west"].id, OFF, version=1, actor="olga")
    load("name,address,collectors_on\nn1,192.0.2.11,\nn2,192.0.2.12,west\n")
    assert modes(fleet) == {"r1": ON, "n1": OFF, "n2": ON}
    assert load("name,comment\nn2,moved\n") == ["comment changed"]
    assert modes(fleet)["n2"] is ON
    text = exported()
    assert "collectors_on" in text.splitlines()[0]
    assert load(text) == []
    assert load("name,collectors_ping_only\nn2,\n") == []  # the list that it leaves out stays
    load("name,collectors_on\nn1,west\n")
    assert modes(fleet)["n1"] is ON


def test_mpos013_retiring_takes_the_token_and_says_what_is_left() -> None:
    """MPOS-013, E.90 #8: that of its name alone; its holder is told why, and gets nothing.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = network()
    service = tokens(fleet)
    west = fleet.collectors["west"]
    other = service.create("site-b", actor="root")
    edit = editor(fleet, peer_url="https://vakr-west.example.net")
    first = edit.retire(west.id, version=1, actor="olga").notes
    assert "if its node uses one of these, revoke it after that node has stopped: " in first[0]
    assert "site-b" in first[0]
    assert "vakr setup --peer-url ''" in first[-1]
    (note,) = edit.restore(west.id, version=2, actor="olga").notes
    assert "if its node has no other one in force, `sudo vakr collector add west`" in note

    own = service.create("west", actor="root")
    fleet.clock.advance(timedelta(seconds=1))
    assert (
        "its replication token is revoked" in edit.retire(west.id, version=3, actor="olga").notes[0]
    )
    assert service.validate(own.token) is None
    assert retired_holder(fleet.uow, own.token, west.id) == "west"
    assert service.validate(other.token) is not None
    assert retired_holder(fleet.uow, other.token, west.id) is None
    back = edit.restore(west.id, version=4, actor="olga")
    assert "`sudo vakr collector add west` on this node makes a new one" in back.notes[0]
    assert retired_holder(fleet.uow, own.token, west.id) is None  # it is in use again
    assert service.validate(own.token) is None
    again = added(fleet)
    assert (again.devices, again.revoked) == (None, None)
    assert service.validate(again.token.token) is not None


def test_mpos013_no_page_judges_a_device_by_a_collector_that_waits() -> None:
    """MPOS-013, E.90 #7, MPOS-007: it stands in the list of positions, and has no verdict.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = alone()
    fleet.poll(fleet.device("r1"))

    def row() -> Any:
        """Read the device's row.

        Args:
            None

        Returns:
            Any: The row.

        Raises:
            None
        """
        return fleet.queries().device_list().rows[0]

    before = row()
    added(fleet)
    now = row()
    assert replace(now, positions=before.positions) == before
    assert [(p.position, p.status.label) for p in now.positions] == [
        ("east", before.status.label), ("west", "Waits for its first report")]  # fmt: skip
    fleet.health(position="west", ago=1)
    assert row().positions[1].status.label != "Waits for its first report"


def test_mpos013_a_collector_of_the_store_keeps_its_start() -> None:
    """MPOS-013: the record refuses another word, and starts On where nobody said anything.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert s.collector().starts is ON
    with pytest.raises(ValidationError, match="starts"):
        s.collector(starts="off")


def test_mpos013_a_device_of_hirdir_gets_the_start_mode_once() -> None:
    """MPOS-013, E.90 #2: when it comes; a later pull leaves what a person chose since.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World(credential="lab")
    west = s.collector("west", starts=OFF)
    with world.uow() as uow:
        uow.collectors.add(s.collector("east"))
        uow.collectors.add(west)
        uow.commit()
    world.apply(doc(devices=[bundled(1, "r1", "192.0.2.1")]))
    assert world.device("r1").mode_at(west.id) is OFF
    bulk = DeviceBulkEditor(world.uow, world.clock, lambda: Checks(frozenset({"lab"})))
    bulk.set_collector([world.device("r1").id], "west", ON, actor="olga")
    world.apply(doc(devices=[bundled(1, "r1", "192.0.2.9"), bundled(2, "r2", "192.0.2.2")]))
    assert [world.device(n).mode_at(west.id) for n in ("r1", "r2")] == [ON, OFF]
