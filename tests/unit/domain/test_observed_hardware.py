"""Deriving hardware from stored object-set values (ADR-038 phase 1a, DISC-004, DISC-008).

The simulator's ENTITY-MIB and CISCO-STACKWISE-MIB records are turned into
stored values as the packaged set files say (the class filter of
``entity-physical``, each object's syntax), so the fixtures, the set files
and the derivation are checked together.

Dependencies:
    pytest, tomllib; tests.simulators.snmp.hardware_dataset; vakr.domain.

Example:
    $ uv run pytest tests/unit/domain/test_observed_hardware.py
"""

import tomllib
from datetime import UTC, datetime
from importlib import resources
from uuid import UUID

import pytest

from tests.simulators.snmp.hardware_dataset import (
    PID,
    ROUTER_PID,
    ROUTER_SERIAL,
    STACK_SERIALS,
    hardware_records,
)
from vakr.domain.enums import DeviceForm
from vakr.domain.hardware import EntityClass, PortState, StackRole, SwitchState
from vakr.domain.ids import DeviceId
from vakr.domain.object_sets import (
    ENTITY_SET,
    STACKWISE_SET,
    SYSTEM_SET,
    ObjectSet,
    RowFilter,
    SetObject,
    Syntax,
)
from vakr.domain.observed_identity import device_hardware, member_number, member_of
from vakr.domain.set_values import MissingReason, ReadOutcome, SetRead, SetValue, StoredSet

AT = datetime(2026, 12, 1, tzinfo=UTC)
DEV = DeviceId(UUID(int=7))
SWITCH_OID = "1.3.6.1.4.1.9.1.2494"


def packaged(name: str) -> ObjectSet:
    """Load one packaged set file into the domain record, as the sets lane's loader will.

    Args:
        name: The set's name, which is its file's name.

    Returns:
        ObjectSet: The set.

    Raises:
        None
    """
    text = resources.files("vakr.defaults").joinpath("objects", f"{name}.toml").read_text()
    entry = tomllib.loads(text)["object_sets"][0]
    rows = entry.get("rows")
    return ObjectSet(
        entry["name"],
        tuple(
            SetObject(o["name"], o["oid"], o.get("table", False), Syntax(o["syntax"]))
            for o in entry["objects"]
        ),
        match=tuple({k: tuple(v) for k, v in m.items()} for m in entry.get("match", [])),
        requires=entry.get("requires"),
        rows=None if rows is None else RowFilter(rows["column"], tuple(rows["values"])),
    )


def _render(tag: str, value: str, syntax: Syntax) -> str:
    """Render a simulator value as stored text.

    Args:
        tag: The snmprec tag.
        value: The snmprec value.
        syntax: The object's syntax.

    Returns:
        str: The stored text.

    Raises:
        None
    """
    if syntax is Syntax.HEX:
        return ":".join(value[i : i + 2] for i in range(0, len(value), 2))
    return bytes.fromhex(value).decode() if tag == "4x" else value


def stored(shape: str, name: str) -> StoredSet:
    """Read one packaged set from a hardware shape, as a reader would store it.

    Args:
        shape: A shape of ``hardware_records``.
        name: The set.

    Returns:
        StoredSet: What the store would hold.

    Raises:
        None
    """
    the_set = packaged(name)
    records = {".".join(map(str, r.oid)): r for r in hardware_records(shape)}
    found = {}
    for obj in the_set.objects:
        prefix = obj.oid + "."
        for oid, rec in records.items():
            if oid.startswith(prefix):
                row = oid[len(prefix) :]
                found[(obj.name, row)] = _render(rec.tag, rec.value, obj.syntax)
    if the_set.rows is not None:
        keep = {r for (o, r), v in found.items() if o == the_set.rows.column
                and v in the_set.rows.values}  # fmt: skip
        found = {k: v for k, v in found.items() if k[1] in keep}
    outcome = ReadOutcome.COMPLETE if found else ReadOutcome.UNSUPPORTED
    values = tuple(SetValue(DEV, name, o, r, v, AT) for (o, r), v in sorted(found.items()))
    return StoredSet(SetRead(DEV, name, AT, outcome), values)


def _system() -> StoredSet:
    """Build the system group of a Catalyst switch.

    Args:
        None

    Returns:
        StoredSet: The ``system`` set.

    Raises:
        None
    """
    values = (SetValue(DEV, SYSTEM_SET, "sys_name", "0", "stack-1.example.net", AT),
              SetValue(DEV, SYSTEM_SET, "sys_object_id", "0", SWITCH_OID, AT))  # fmt: skip
    return StoredSet(SetRead(DEV, SYSTEM_SET, AT, ReadOutcome.COMPLETE), values)


def sets(shape: str) -> dict[str, StoredSet]:
    """Return all three stored sets of a shape.

    Args:
        shape: A shape of ``hardware_records``.

    Returns:
        dict[str, StoredSet]: By set name.

    Raises:
        None
    """
    return {SYSTEM_SET: _system(), ENTITY_SET: stored(shape, ENTITY_SET),
            STACKWISE_SET: stored(shape, STACKWISE_SET)}  # fmt: skip


def test_adr038_a_stack_of_three_shows_its_members_and_active_switch() -> None:
    """ADR-038 decisions 1 and 3: a stack(11) row makes a stack; members join their chassis.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    seen = device_hardware(sets("stack3"))
    assert seen.form is DeviceForm.STACK
    assert [e.entity_class for e in seen.hardware.entries] == [EntityClass.STACK] + [
        EntityClass.CHASSIS
    ] * 3  # the power supplies, fans and ports are left out
    assert [(m.switch_number, m.serial_number, m.model, m.role) for m in seen.members] == [
        (1, STACK_SERIALS[1], PID, StackRole.MASTER), (2, STACK_SERIALS[2], PID, StackRole.STANDBY),
        (3, STACK_SERIALS[3], PID, StackRole.MEMBER)]  # fmt: skip
    assert seen.members[0].active
    assert seen.members[0].mac == "00:00:5e:00:53:01"
    assert (seen.identity.pid, seen.identity.serial_number) == (PID, STACK_SERIALS[1])
    assert seen.identity.enterprise_number == 9
    assert seen.identity.vendor is None
    assert seen.identity.reasons == {"vendor": MissingReason.BLANK}
    assert {s for _, s in seen.stack_ports} == {PortState.UP}


def test_adr038_a_missing_member_keeps_its_switch_row_without_hardware() -> None:
    """ADR-038, DISC-008: a provisioned member with no chassis has no serial, never a blank.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    seen = device_hardware(sets("stack_missing"))
    gone = seen.members[2]
    assert (gone.switch_number, gone.serial_number, gone.model) == (3, None, None)
    assert (gone.role, gone.state) == (StackRole.NOT_MEMBER, SwitchState.PROVISIONED)
    assert len([e for e in seen.hardware.entries if e.entity_class is EntityClass.CHASSIS]) == 2
    assert PortState.DOWN in {s for _, s in seen.stack_ports}


def test_adr038_a_router_is_single_and_has_no_members() -> None:
    """ADR-038: one chassis is ``single``; its identity is the chassis's.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    seen = device_hardware(sets("router"))
    assert seen.form is DeviceForm.SINGLE
    assert seen.members == ()
    assert seen.identity.pid == ROUTER_PID
    assert seen.identity.serial_number == ROUTER_SERIAL
    assert seen.identity.vendor == "Cisco Systems Inc"
    assert seen.identity.reasons == {}


def test_e46_a_switch_alone_under_a_stack_entry_is_single() -> None:
    """E.46 #11: one chassis under a stack(11) entry, as a Catalyst 9300 alone reports, is single.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    stack = stored("stack3", ENTITY_SET)
    alone = StoredSet(stack.read, tuple(v for v in stack.values if v.row_index in {"1", "1000"}))
    assert {e.entity_class for e in device_hardware({ENTITY_SET: alone}).hardware.entries} == {
        EntityClass.STACK, EntityClass.CHASSIS}  # fmt: skip
    assert device_hardware({ENTITY_SET: alone}).form is DeviceForm.SINGLE


@pytest.mark.parametrize(("entity", "reason"), [
    (None, MissingReason.NOT_READ),
    (StoredSet(SetRead(DEV, ENTITY_SET, AT, ReadOutcome.UNSUPPORTED)), MissingReason.UNSUPPORTED),
    (StoredSet(SetRead(DEV, ENTITY_SET, AT, ReadOutcome.FAILED)), MissingReason.READ_FAILED),
    (StoredSet(SetRead(DEV, ENTITY_SET, AT, ReadOutcome.PARTIAL, failed=("class",))),
     MissingReason.READ_FAILED),
    (StoredSet(SetRead(DEV, ENTITY_SET, AT, ReadOutcome.COMPLETE)), MissingReason.NOT_FOUND),
])  # fmt: skip
def test_disc008_no_entity_mib_is_null_with_a_reason(entity: StoredSet | None,
                                                     reason: MissingReason) -> None:  # fmt: skip
    """DISC-008: a device without ENTITY-MIB has no hardware and says why; never a blank.

    Args:
        entity: The ``entity-physical`` set, or ``None`` when never read.
        reason: The reason expected.

    Returns:
        None

    Raises:
        None
    """
    found = {SYSTEM_SET: _system()} | ({} if entity is None else {ENTITY_SET: entity})
    seen = device_hardware(found)
    assert (seen.hardware.entries, seen.hardware.reason, seen.form) == ((), reason, None)
    assert seen.identity.pid is None
    assert seen.identity.reasons["pid"] is reason
    assert sets("none")[ENTITY_SET].read.outcome is ReadOutcome.UNSUPPORTED


def test_disc008_a_blank_system_value_is_null_with_a_reason() -> None:
    """DISC-004, DISC-008, E.46 #5: a blank ``sysContact`` is ``None`` and ``blank``, never "".

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    blank = SetValue(DEV, SYSTEM_SET, "sys_contact", "0", "", AT)
    system = _system()
    read = StoredSet(system.read, (*system.values, blank))
    seen = device_hardware({SYSTEM_SET: read}).system
    assert (seen.name, seen.contact) == ("stack-1.example.net", None)
    assert seen.reasons == {"descr": MissingReason.NOT_FOUND, "contact": MissingReason.BLANK,
                            "location": MissingReason.NOT_FOUND}  # fmt: skip
    never = device_hardware({})
    assert set(never.system.reasons.values()) == {MissingReason.NOT_READ}
    assert never.identity.reasons["enterprise_number"] is MissingReason.NOT_READ


def test_adr038_two_masters_give_no_identity_and_members_keep_their_maker() -> None:
    """ADR-038, E.46 #12: with two masters vakr never guesses; each member has its maker (P-336).

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    found = sets("stack3")
    entity = found[ENTITY_SET]
    makers = tuple(SetValue(DEV, ENTITY_SET, "mfg_name", str(n * 1000), "Cisco", AT)
                   for n in STACK_SERIALS)  # fmt: skip
    found[ENTITY_SET] = StoredSet(entity.read, tuple(
        v for v in entity.values if v.object_name != "mfg_name") + makers)  # fmt: skip
    stack = found[STACKWISE_SET]
    found[STACKWISE_SET] = StoredSet(stack.read, tuple(
        v if (v.object_name, v.row_index) != ("role", "2000") else SetValue(
            DEV, STACKWISE_SET, "role", "2000", "1", AT) for v in stack.values))  # fmt: skip
    seen = device_hardware(found)
    assert [m.vendor for m in seen.members] == ["Cisco"] * 3
    assert [m.active for m in seen.members] == [True, True, False]
    assert (seen.identity.pid, seen.identity.serial_number) == (None, None)
    assert seen.identity.reasons["serial_number"] is MissingReason.NOT_FOUND


def test_e46_a_switch_number_given_twice_is_no_member() -> None:
    """E.46 #12: two rows that give one switch number are a conflict; neither is a member.

    hirdir refuses a stack's whole row that gives a position twice (P-336), and the
    device page keys its members on the number.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    found = sets("stack3")
    stack = found[STACKWISE_SET]
    twice = SetValue(DEV, STACKWISE_SET, "switch_number", "2000", "1", AT)  # switch 2 says 1
    found[STACKWISE_SET] = StoredSet(stack.read, tuple(
        v if (v.object_name, v.row_index) != ("switch_number", "2000") else twice
        for v in stack.values))  # fmt: skip
    seen = device_hardware(found)
    assert [m.switch_number for m in seen.members] == [3]
    assert seen.identity.reasons["serial_number"] is MissingReason.NOT_FOUND  # its master is gone


@pytest.mark.parametrize(("name", "number"), [
    ("TenGigabitEthernet2/1/4", 2), ("GigabitEthernet1/0/48", 1), ("StackPort3/1", 3),
    ("StackSub-St2-1", 2), ("StackSub-St10-2", 10), ("StackPort2", None),
    ("GigabitEthernet0/0", 0), ("Vlan20", None), ("Port-channel1", None), (None, None),
])  # fmt: skip
def test_adr038_an_interface_is_on_the_member_of_its_first_number(
    name: str | None, number: int | None
) -> None:
    """ADR-038 decision 3: on Cisco, the first number before a slash is the switch number.

    A Catalyst 9300 names its stack ports ``StackSub-St<switch>-<port>`` (E.46 #65).

    Args:
        name: ``ifName``.
        number: The member number expected.

    Returns:
        None

    Raises:
        None
    """
    members = device_hardware(sets("stack3")).members
    assert member_number(name) == number
    found = member_of(name, members)
    assert (found.switch_number if found else None) == (number if number in (1, 2, 3) else None)


def test_adr038_the_set_files_hold_every_object_the_derivation_reads() -> None:
    """ADR-038: the packaged sets' object names are those ``vakr.domain.observed`` reads.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    entity, stackwise = packaged(ENTITY_SET), packaged(STACKWISE_SET)
    assert {o.name for o in entity.objects} == {
        "descr", "contained_in", "class", "parent_rel_pos", "name", "hardware_rev",
        "software_rev", "serial_num", "mfg_name", "model_name", "vendor_type"}  # fmt: skip
    assert entity.rows == RowFilter("class", ("3", "11"))
    assert entity.match == ()
    assert {o.name for o in stackwise.objects} == {
        "switch_number", "role", "state", "mac", "port_state"}  # fmt: skip
    assert stackwise.requires == "switch_number"
    assert all(o.table for o in (*entity.objects, *stackwise.objects))
