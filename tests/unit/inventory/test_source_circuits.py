"""Circuits that land, wait, leave, and stay where they are (CFG-018, E.43 #24 to #29).

Dependencies:
    pytest; tests.unit.inventory.source_small, source_worlds.

Example:
    $ uv run pytest tests/unit/inventory/test_source_circuits.py
"""

from dataclasses import replace
from typing import Any
from uuid import UUID

import pytest

from tests.contract import contract_samples as samples
from tests.unit.inventory.source_small import H, Row, circuit, device, doc, tomb
from tests.unit.inventory.source_worlds import World, waits
from vakr.domain.enums import InterestClass, InterfaceLifecycle
from vakr.domain.interfaces import Interface, InterfaceAnnotation
from vakr.domain.ownership import API_MANAGED
from vakr.domain.paging import PageRequest
from vakr.inventory.reads import device_interfaces
from vakr.ports.metadata import AuditFilter

R1, R2 = device(1, "r1", "192.0.2.1"), device(2, "r2", "192.0.2.2")
EMPTY = InterfaceAnnotation()


def landed(**fields: Any) -> tuple[World, Interface]:
    """Start with circuit 9 on Gi0/0/1 of ``r1``, and ``r2`` beside it.

    Args:
        **fields: Values of the circuit to replace.

    Returns:
        tuple[World, Interface]: The store, and the interface.

    Raises:
        None
    """
    world = World()
    world.apply(doc(devices=[R1, R2]))
    port = world.port("r1", "GigabitEthernet0/0/1")
    world.apply(doc(devices=[R1, R2], circuits=[circuit(9, (1, "Gi0/0/1"), **fields)]))
    assert world.note(port).circuit_hid == UUID(H(9))
    return world, port


@pytest.mark.parametrize("field", ["carrier", "circuit_type", "carrier_circuit_id",
                                   "enterprise_circuit_id"])  # fmt: skip
def test_meta018_a_text_that_vakr_cannot_store_holds_back_its_circuit_alone(field: str) -> None:
    """META-018, E.43 #13: the circuit is named with its interface, and the rest is applied.

    Args:
        field: The text with a space at its end.

    Returns:
        None

    Raises:
        None
    """
    world, port = landed()
    before = world.note(port)
    text: dict[str, Any] = {field: "Example "}
    bad = circuit(9, (1, "Gi0/0/1"), **text)
    plan = world.apply(doc(devices=[R1, R2, device(3, "r3", "192.0.2.3")], circuits=[bad]))
    assert [c.name for c in plan.changes] == ["r3"]
    (why,) = waits(plan).values()
    assert why == (f"vakr can't store it on r1 GigabitEthernet0/0/1: {field} must not start or end "
                   "with whitespace; correct it in hirdir")  # fmt: skip
    assert world.note(port) == before


def test_e43_a_circuit_that_waits_on_its_interface_stays_there() -> None:
    """E.43 #24, #29: discovery found the name twice; another circuit took the place; no name.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    for rows in (
        [circuit(9, (1, "Gi0/0/1")), circuit(8, (1, "GigabitEthernet0/0/1"))],
        [circuit(9, (1, None))],
        [circuit(9, (1, "Gi0/0/1"), port_mbps=99_999_999)],
        [circuit(9, (1, "Gi0/0/1"), (1, "gi0/0/1"))],
        [circuit(9, (1, "Gi0/0/1"), record_status="draft")],
        [circuit(9, (2, "Gi0/0/1"), record_status="archived")],
    ):
        world, port = landed()
        before = world.note(port)
        assert waits(world.apply(doc(devices=[R1, R2], circuits=rows)))
        assert world.note(port) == before
    world, port = landed()
    before = world.note(port)
    world.port("r1", "GigabitEthernet0/0/1", if_index=77)
    plan = world.apply(doc(devices=[R1, R2], circuits=[circuit(9, (1, "Gi0/0/1"))]))
    assert "r1 has 2 interfaces named Gi0/0/1" in waits(plan)["circuit E9"]
    assert world.note(port) == before


@pytest.mark.parametrize(
    ("devices", "tombs"),
    [
        ([device(1, "r1", "192.0.2.1", status="removed"), R2], []),
        ([R2], [tomb("device", 1)]),
        ([R2], []),
        ([R1, R2], []),
    ],
)
def test_cfg018_a_circuit_that_moved_leaves_nothing_behind(
    devices: list[Row], tombs: list[Row]
) -> None:
    """CFG-018, row 13: also where the device that it left ended, or isn't spoken of.

    Args:
        devices: The devices of the bundle.
        tombs: Its tombstones.

    Returns:
        None

    Raises:
        None
    """
    world, port = landed()
    other = world.port("r2", "GigabitEthernet0/0/1")
    world.apply(doc(devices=devices, tombstones=tombs, circuits=[circuit(9, (2, "Gi0/0/1"))]))
    assert world.note(port) == EMPTY
    assert world.note(other).circuit_hid == UUID(H(9))


@pytest.mark.parametrize(
    "words",
    [{"status": "removed"}, {"record_status": "retired"}, {"status": "asleep"}, {"status": None}],
)
def test_e43_nothing_changes_on_a_device_that_is_not_taken(words: dict[str, Any]) -> None:
    """E.43 #3: the device ended, or vakr can't read it. Its circuit stays, and as it was.

    Args:
        words: What hirdir says of the device.

    Returns:
        None

    Raises:
        None
    """
    world, port = landed()
    before = world.note(port)
    new = circuit(9, (1, "Gi0/0/1"), carrier="Globex")
    world.apply(doc(devices=[device(1, "r1", "192.0.2.1", **words), R2], circuits=[new]))
    assert world.note(port) == before


@pytest.mark.parametrize("one", [device(1, "r1", "224.0.0.1"), device(1, "r2", "192.0.2.1")])
def test_e43_circuits_go_on_where_the_device_waits(one: Row) -> None:
    """E.43 #11: vakr has the device, and only its own change waits.

    Args:
        one: The device in hirdir.

    Returns:
        None

    Raises:
        None
    """
    world, port = landed()
    new = circuit(9, (1, "Gi0/0/1"), carrier="Globex")
    assert waits(world.apply(doc(devices=[one, R2], circuits=[new])))
    assert world.note(port).carrier == "Globex"


def test_meta020_a_circuit_comes_back_with_its_device() -> None:
    """META-020: hirdir ends nothing on a device that vakr manages, and has it back (E.43 #33).

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    mine = samples.device("lab", hid=UUID(H(7)), poll_address="192.0.2.7")
    world.store(mine)
    note = InterfaceAnnotation(circuit_hid=UUID(H(9)), carrier="ACME", is_wan_circuit=True)
    port = world.port("lab", "Gi0/0/1", annotation=note)
    world.apply(doc(devices=[R1], tombstones=[tomb("circuit", 9)]))
    assert world.note(port) == note
    plan = world.apply(doc(devices=[R1, device(7, "lab", "192.0.2.7")],
                           circuits=[circuit(9, (7, "Gi0/0/1"), carrier="Globex")]))  # fmt: skip
    assert waits(plan) == {}
    assert world.note(port).carrier == "Globex"


def test_e43_two_devices_that_stand_for_one_leave_its_circuits() -> None:
    """E.43 #17: nobody can say what is on the device, so nothing is taken off.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world, port = landed()
    before = world.note(port)
    heirs = [device(n, f"r{n}", f"192.0.2.{n}", replaces=(1,)) for n in (3, 4)]
    plan = world.apply(doc(devices=[*heirs, R2], circuits=[circuit(9, (3, "Gi0/0/1"))]))
    assert "the device r3 waits" in waits(plan)["circuit E9"]
    assert world.note(port) == before


def test_cfg018_a_circuit_ends() -> None:
    """CFG-018, row 13: its record is retired, or a tombstone says so; an unknown reason doesn't.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    here = circuit(9, (1, "Gi0/0/1"))
    for rows, tombs, ends in (
        ([here | {"record_status": "retired"}], [], True),
        ([], [tomb("circuit", 9, "deleted")], True),
        ([], [tomb("circuit", 9, "sold")], False),
        ([], [], False),
    ):
        world, port = landed()
        done = world.apply(doc(devices=[R1, R2], circuits=rows, tombstones=tombs))
        assert (world.note(port) == EMPTY) is ends
        texts = [n.text for n in done.notes if n.kind == "interface"]
        assert len(texts) == (0 if ends else 1), texts


def test_e43_another_circuit_brings_nothing_of_the_one_before() -> None:
    """E.43 #4: what circuit 8 leaves out is blank, and not circuit 9's; vakr's own fields stay.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world, port = landed(carrier_circuit_id="CKT-9")
    with world.uow() as uow:
        now = next(i for i in device_interfaces(uow, port.device_id) if i.id == port.id)
        uow.interfaces.update(replace(now, annotation=replace(now.annotation, sticky=True)),
                              writer=API_MANAGED)  # fmt: skip
        uow.commit()
    new = circuit(8, (1, "Gi0/0/1"), carrier=None)
    del new["carrier_circuit_id"]
    world.apply(doc(devices=[R1, R2], circuits=[new]))
    note = world.note(port)
    assert (note.circuit_hid, note.carrier, note.carrier_circuit_id) == (UUID(H(8)), None, None)
    assert note.sticky


def test_e43_hirdir_changes_its_own_circuit_without_a_question() -> None:
    """E.43 #28: only what a person typed is asked about, and capitals don't count there.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world, port = landed()
    world.apply(doc(devices=[R1, R2], circuits=[circuit(9, (1, "Gi0/0/1"), carrier="Globex",
                                                        down_mbps=300)]))  # fmt: skip
    assert (world.note(port).carrier, world.note(port).down_bps) == ("Globex", 300_000_000)


def test_e43_typed_circuits_that_hirdir_does_not_have_are_listed() -> None:
    """E.43 #28: one is listed and stays; rates alone are no circuit; a retired port is passed over.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.apply(doc(devices=[R1]))
    note = InterfaceAnnotation(carrier="ACME")
    port = world.port("r1", "Gi0/0/1", annotation=note)
    world.port("r1", "Gi0/0/2", if_index=2, annotation=InterfaceAnnotation(down_bps=10**6))
    world.port("r1", "Gi0/0/3", if_index=3, annotation=note, lifecycle=InterfaceLifecycle.RETIRED)
    done = world.apply(doc(devices=[R1]))
    ((name, text),) = [(n.name, n.text) for n in done.notes if n.kind == "interface"]
    assert name == "r1 Gi0/0/1"
    assert text == "its circuit is vakr's own, and hirdir has none there; it stays"
    assert world.note(port) == note
    asked = world.apply(doc(devices=[R1], circuits=[circuit(9, (1, "Gi0/0/1"))]))
    assert "carrier: ACME -> Example Carrier. Confirm it" in waits(asked)["circuit E9"]
    assert not any(n.kind == "interface" for n in asked.notes)  # it is said once


def test_e43_each_place_of_a_circuit_waits_by_itself() -> None:
    """E.43 #24: both sides on one device wait with a reason each.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.apply(doc(devices=[R1]))
    plan = world.apply(doc(devices=[R1], circuits=[circuit(9, (1, "Gi0/0/1"), (1, "Gi0/0/2"))]))
    assert [w.reason for w in plan.waiting] == [
        "r1 has no interface Gi0/0/1 yet", "r1 has no interface Gi0/0/2 yet"]  # fmt: skip


def test_e43_a_typed_circuit_is_not_called_unknown_where_hirdir_has_one() -> None:
    """E.43 #28: hirdir's circuit for that interface waits, or the device ended: one line is enough.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    here = (1, "Gi0/0/1")
    for rows, one in (
        ([circuit(9, here, port_mbps=99_999_999)], R1),
        ([circuit(9, here), circuit(8, here)], R1),
        ([circuit(9, here, carrier="Example ")], R1),
        ([circuit(9, here, record_status="draft")], R1),
        ([circuit(9, here)], device(1, "r1", "192.0.2.1", status="removed")),
    ):
        world = World()
        world.apply(doc(devices=[R1]))
        world.port("r1", "GigabitEthernet0/0/1", annotation=InterfaceAnnotation(carrier="ACME"))
        plan = world.apply(doc(devices=[one], circuits=rows))
        assert [n.text for n in plan.notes if n.kind == "interface"] == []


def test_cfg018_a_circuit_ends_wherever_it_is() -> None:
    """CFG-018, row 13, E.43 #17: also on a device that two of the bundle stand for.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world, port = landed()
    heirs = [device(n, f"r{n}", f"192.0.2.{n}", replaces=(1,)) for n in (3, 4)]
    done = world.apply(doc(devices=[*heirs, R2], tombstones=[tomb("circuit", 9)]))
    assert world.note(port) == EMPTY
    assert not any(n.kind == "interface" for n in done.notes)


def test_mvp_acc10_a_circuit_that_takes_back_an_ignore_says_so() -> None:
    """MVP-ACC-10, E.45 #19, #25: the gaps report sees hirdir's circuit clear an Ignore.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    world = World()
    world.apply(doc(devices=[R1, R2]))
    note = InterfaceAnnotation(interest=InterestClass.IGNORED)
    port = world.port("r1", "GigabitEthernet0/0/1", annotation=note)
    world.apply(doc(devices=[R1, R2], circuits=[circuit(9, (1, "Gi0/0/1"))]))
    assert world.note(port).interest is None
    with world.uow() as uow:
        audit = uow.audit.list_page(PageRequest(), AuditFilter(object_id=port.id)).items
    assert sorted(a.action for a in audit) == ["interface.unignore",
                                               "inventory.source.interface.update"]  # fmt: skip
