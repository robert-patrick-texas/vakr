"""ENTITY-MIB and CISCO-STACKWISE-MIB records for the simulators (ADR-038 phase 1a).

Four shapes of hardware, added to a device of ``iosxe_dataset``:

- ``stack3``: a Catalyst 9300 stack of three. ENTITY-MIB has one stack(11)
  row (index 1) and a chassis(3) row for each switch (index 1000 times its
  number), with a power supply, a fan and a port in each, which the
  ``entity-physical`` set must leave out. CISCO-STACKWISE-MIB's switch table
  is indexed by those chassis rows: switch 1 is master, 2 standby, 3 member,
  all ready; each switch has two stack ports, up.
- ``stack_missing``: the same stack with switch 3 gone. Its chassis row is
  absent; its switch row stays, provisioned(9) and notMember(3), with a zero
  MAC, as a 9300 keeps a provisioned member; the ports toward it are down.
- ``router``: one chassis(3) row and two modules, and no stack table.
- ``none``: no ENTITY-MIB at all, as every device of ``iosxe_dataset`` is today.

Values follow the shape of Cisco's ENTITY-MIB on IOS XE: the model name is the
PID, the name is ``Switch N``, and a stack's maker name is blank. Each chassis
and the stack row have the maker's code, ``entPhysicalVendorType``, under Cisco's number. Serial
numbers are made up (``FOC0000`` prefix) and match no real device.

Dependencies:
    tests.simulators.snmp.snmprec: ``Record``.

Example:
    >>> sorted(r.value for r in hardware_records("stack3") if r.oid[-2] == 11 and r.value)
    ['FOC0000A101', 'FOC0000A102', 'FOC0000A103']
    >>> hardware_records("none")
    []
"""

from tests.simulators.snmp.snmprec import Record

ENT = (1, 3, 6, 1, 2, 1, 47, 1, 1, 1, 1)
"""entPhysicalEntry (RFC 6933)."""
CSW_SWITCH = (1, 3, 6, 1, 4, 1, 9, 9, 500, 1, 2, 1, 1)
"""cswSwitchInfoEntry, indexed by entPhysicalIndex (CISCO-STACKWISE-MIB)."""
CSW_PORT = (1, 3, 6, 1, 4, 1, 9, 9, 500, 1, 2, 2, 1)
"""cswStackPortInfoEntry, indexed by ifIndex."""
PID = "C9300-48P"
STACK_SERIALS = {1: "FOC0000A101", 2: "FOC0000A102", 3: "FOC0000A103"}
"""The made-up serial number of each switch of the stack, by switch number."""
ROUTER_SERIAL = "FGL0000R201"
ROUTER_PID = "C8300-1N1S-6T"
STACK_CODE = "1.3.6.1.4.1.9.12.3.1.9.127.11"
"""entPhysicalVendorType of a Catalyst 9300's chassis (E.76)."""
ROUTER_CODE = "1.3.6.1.4.1.9.12.3.1.3.2071"
SOFTWARE = "17.09.05"
_ROLES = {1: 1, 2: 4, 3: 2}  # master, standby, member


def _entity(index: int, cls: int, parent: int, pos: int, descr: str, name: str, *,
            model: str = "", serial: str = "", mfg: str = "",
            code: str = "0.0") -> list[Record]:  # fmt: skip
    """Build the columns of one entPhysicalTable row that the sets read.

    Args:
        index: entPhysicalIndex.
        cls: entPhysicalClass (IANAPhysicalClass).
        parent: entPhysicalContainedIn; 0 for none.
        pos: entPhysicalParentRelPos; -1 for none.
        descr: entPhysicalDescr.
        name: entPhysicalName.
        model: entPhysicalModelName; blank for none.
        serial: entPhysicalSerialNum; blank for none.
        mfg: entPhysicalMfgName; blank for none.
        code: entPhysicalVendorType; ``0.0`` for not known.

    Returns:
        list[Record]: The row's columns.

    Raises:
        None
    """
    software = SOFTWARE if cls == 3 else ""
    hardware = "V02" if cls == 3 else ""
    cols = {2: ("4", descr), 3: ("6", code), 4: ("2", str(parent)), 5: ("2", str(cls)),
            6: ("2", str(pos)), 7: ("4", name), 8: ("4", hardware), 10: ("4", software),
            11: ("4", serial), 12: ("4", mfg), 13: ("4", model)}  # fmt: skip
    return [Record((*ENT, col, index), tag, value) for col, (tag, value) in cols.items()]


def _member(number: int, present: bool) -> list[Record]:
    """Build one stack member: its chassis and parts, its switch row, and its stack ports.

    Args:
        number: The switch number, 1 to 9.
        present: False for a member that is provisioned but gone.

    Returns:
        list[Record]: Its records.

    Raises:
        None
    """
    base = number * 1000
    rows = []
    if present:
        rows += _entity(base, 3, 1, number, PID, f"Switch {number}", model=PID,
                        serial=STACK_SERIALS[number], code=STACK_CODE)  # fmt: skip
        rows += _entity(base + 10, 6, base, 1, "Power Supply A", f"Switch {number} - PSA")
        rows += _entity(base + 20, 7, base, 2, "Fan Tray 1", f"Switch {number} - Fan 1")
        rows += _entity(base + 101, 10, base, 3, "Gigabit Ethernet",
                        f"GigabitEthernet{number}/0/1")  # fmt: skip
    state, role = (4, _ROLES[number]) if present else (9, 3)
    mac = f"00005e0053{number:02x}" if present else "000000000000"
    rows += [Record((*CSW_SWITCH, 1, base), "66", str(number)),
             Record((*CSW_SWITCH, 3, base), "2", str(role)),
             Record((*CSW_SWITCH, 6, base), "2", str(state)),
             Record((*CSW_SWITCH, 7, base), "4x", mac)]  # fmt: skip
    for port in (1, 2):
        rows.append(Record((*CSW_PORT, 1, 60 + number * 2 + port), "2", "1" if present else "2"))
    return rows


def hardware_records(shape: str) -> list[Record]:
    """Return the ENTITY-MIB and CISCO-STACKWISE-MIB records of one shape, in OID order.

    Args:
        shape: ``stack3``, ``stack_missing``, ``router`` or ``none``.

    Returns:
        list[Record]: The records; add them to a device's ``device_records``.

    Raises:
        ValueError: For an unknown shape.
    """
    if shape == "none":
        return []
    if shape == "router":
        rows = _entity(1, 3, 0, -1, "Cisco C8300-1N1S-6T Chassis", "Chassis", model=ROUTER_PID,
                       serial=ROUTER_SERIAL, mfg="Cisco Systems Inc", code=ROUTER_CODE)  # fmt: skip
        rows += _entity(2, 9, 1, 0, "Cisco C8300-1N1S-6T Built-In NIM", "module 0")
        rows += _entity(3, 6, 1, 1, "Cisco C8300 Power Supply", "Power Supply Module 0")
    elif shape in ("stack3", "stack_missing"):
        rows = _entity(
            1, 11, 0, -1, "c93xx Stack", "c93xx Stack", code="1.3.6.1.4.1.9.12.3.1.11.22"
        )
        for number in (1, 2, 3):
            rows += _member(number, present=shape == "stack3" or number != 3)
    else:
        raise ValueError(f"unknown hardware shape {shape!r}")
    return sorted(rows, key=lambda r: r.oid)
