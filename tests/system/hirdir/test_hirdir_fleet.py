"""Tests of the simulated fleet for the system test with hirdir (CFG-025, ADR-038).

``fleet.py`` gives ``lab-stk-01`` the Catalyst 9300 stack of three and
``lab-rtr-01`` a router's ENTITY-MIB with no stack table, and writes what
hirdir is to show of them once vakr reports what it saw (P-336, blueprint
E.46 #58). ``make hirdir-test`` needs Docker and hirdir's package, so these
tests check the files it starts from.

Dependencies:
    tests.system.hirdir.fleet: The writer under test.
    tests.simulators.snmp: The hardware dataset and the ``.snmprec`` reader.

Example:
    $ uv run pytest tests/system/hirdir/test_hirdir_fleet.py
"""

from pathlib import Path

from tests.simulators.snmp.hardware_dataset import CSW_SWITCH, ENT, ROUTER_SERIAL, STACK_SERIALS
from tests.simulators.snmp.snmprec import read_snmprec
from tests.system.hirdir.fleet import write_fleet

_CLASS = (*ENT, 5)


def test_cfg025_the_stack_and_one_router_have_hardware(tmp_path: Path) -> None:
    """The stack has its three switches, one router its chassis, the others no ENTITY-MIB.

    Args:
        tmp_path: The fleet's directory.

    Returns:
        None

    Raises:
        None
    """
    write_fleet(tmp_path / "fleet", "192.0.2.")
    (data,) = (tmp_path / "fleet" / "sim" / "data").iterdir()  # named by the run's community
    hosts = (tmp_path / "fleet" / "addresses.txt").read_text().split()
    records = {host.rsplit(".", 1)[1]: read_snmprec(data / f"1.3.6.1.6.1.1.{index}.snmprec")
               for index, host in enumerate(hosts)}  # fmt: skip
    classes = {host: sorted(r.value for r in found if r.oid[:-1] == _CLASS)
               for host, found in records.items()}  # fmt: skip
    assert classes["45"] == ["10", "10", "10", "11", "3", "3", "3", "6", "6", "6", "7", "7", "7"]
    assert classes["40"] == ["3", "6", "9"]
    assert {host for host, found in classes.items() if not found} == {"41", "42", "43", "44", "46"}
    values = {host: {r.value for r in found} for host, found in records.items()}
    assert set(STACK_SERIALS.values()) <= values["45"]
    assert ROUTER_SERIAL in values["40"]
    assert not any(r.oid[: len(CSW_SWITCH)] == CSW_SWITCH for r in records["40"])


def test_cfg025_what_hirdir_is_to_show(tmp_path: Path) -> None:
    """seen/NAME holds the lines of ``inv.py hardware NAME``, in the words of P-336.

    Args:
        tmp_path: The fleet's directory.

    Returns:
        None

    Raises:
        None
    """
    write_fleet(tmp_path / "fleet", "192.0.2.")
    seen = tmp_path / "fleet" / "seen"
    assert (seen / "lab-rtr-01").read_text() == "C8300-1N1S-6T FGL0000R201\n"
    assert (seen / "lab-stk-01").read_text().splitlines() == [
        "1 FOC0000A101 C9300-48P master",
        "2 FOC0000A102 C9300-48P standby",
        "3 FOC0000A103 C9300-48P member",
    ]
    assert (seen / "lab-rtr-04").read_text() == "None None\n"
