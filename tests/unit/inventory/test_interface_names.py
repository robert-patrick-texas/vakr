"""CFG-017: one rule for the names of interfaces, in files, imports, claims and commands (META-024).

``Gi0/0/1`` and ``GigabitEthernet0/0/1`` are one port. The rule and its test
vectors are the shared format's. The forms that the format marks as proposed
are left out (E.43 #24).

Dependencies:
    pytest; tests.unit.inventory.bulk_fixtures; vakr.inventory.

Example:
    $ uv run pytest tests/unit/inventory/test_interface_names.py
"""

import json
from importlib.resources import files
from pathlib import Path

import pytest

from tests.unit.inventory.bulk_fixtures import CLOCK, Seeded, plan_of, seeded, toml_doc
from vakr.domain.errors import NotFoundError
from vakr.inventory.claim import ClaimError, claim_interface
from vakr.inventory.edits.records import find_interface
from vakr.inventory.import_file import parse_import
from vakr.inventory.interface_names import PROPOSED, TABLE_FILE, interface_key, same_interface
from vakr.inventory.model import InventoryFile
from vakr.inventory.plan_interfaces import interface_changes
from vakr.inventory.snapshot import load_snapshot
from vakr.inventory.validate import unique_problems

SHARED = Path(__file__).resolve().parents[3] / "contract/netops/contract" / TABLE_FILE
TABLE = json.loads(SHARED.read_text("utf-8"))
VECTORS = TABLE["vectors"]
CORE = '[[devices]]\nname = "core9"\naddress = "192.0.2.30"\n'
"""``core9`` has one interface, which it reports as ``Te1/0/1``."""
NOTE = '[[interface_annotations]]\ndevice = "core9"\nifname = "{}"\n'


def problems_of(inv: InventoryFile) -> list[str]:
    """List what makes the entries of one file clash.

    Args:
        inv: The file.

    Returns:
        list[str]: One ``path: reason`` line for each.

    Raises:
        None
    """
    found = []
    unique_problems(inv, found)
    return [str(issue) for issue in found]


def test_cfg017_the_packaged_table_is_the_shared_one() -> None:
    """CFG-017, E.43 #1: vakr carries the same bytes as the copy of the shared format.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If one copy was changed alone.
    """
    assert files("vakr.defaults").joinpath(TABLE_FILE).read_bytes() == SHARED.read_bytes()


@pytest.mark.parametrize("vector", VECTORS, ids=lambda v: v["given"].strip())
def test_cfg017_every_vector_of_the_shared_format_holds(vector: dict[str, str]) -> None:
    """CFG-017, META-024: each name gives its form; a proposed form stays as written.

    Args:
        vector: A name, its form, and where the rule came from.

    Returns:
        None

    Raises:
        AssertionError: If the form differs.
    """
    proposed = vector["source"] == "proposed"
    assert (interface_key(vector["given"]) == vector["key"]) is not proposed
    if proposed:
        assert interface_key(vector["given"]) == vector["given"].lower()


def test_cfg017_the_forms_left_out_are_the_ones_the_table_calls_proposed() -> None:
    """E.43 #24: the table says "proposed" in words, so this holds our list to it.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If a type with a proposed form has none in the list, or
            the list has a form of another type.
    """
    marked = [one for one in TABLE["types"] if "proposed" in one["status"]]
    forms = [{*one["short"], *one["aliases"]} for one in marked]
    assert all(its & PROPOSED for its in forms)
    assert set().union(*forms) >= PROPOSED
    assert all(set(one["aliases"]) <= PROPOSED for one in TABLE["types"])


def test_cfg017_an_exact_name_wins_and_a_blank_one_means_none() -> None:
    """META-024: a name finds the port that has it, else the ones that compare alike.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If another port is found.
    """
    ports = ["Ethernet0", "eth0", "Gi0/0/1", ""]
    assert same_interface(ports, "eth0", str) == ["eth0"]
    assert same_interface(ports, "ETH0", str) == ["Ethernet0", "eth0"]
    assert same_interface(ports, "GigabitEthernet 0/0/1", str) == ["Gi0/0/1"]
    assert same_interface(ports, " ", str) == []


def test_cfg017_two_forms_of_one_interface_are_one_entry_of_a_file() -> None:
    """CFG-017, CONF-008: a file or an import that lists one port twice is refused.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If the second form is taken.
    """
    inv = toml_doc(CORE + NOTE.format("Te1/0/1") + NOTE.format("TenGigabitEthernet1/0/1"))
    assert problems_of(inv) == [
        "interface_annotations[1].ifname: this device and interface already used by "
        "interface_annotations[0]"
    ]
    rows = b"device,ifname,tags\ncore9,Te1/0/1,wan\ncore9,te 1/0/1,wan\ncore8,Te1/0/1,wan\n"
    assert problems_of(parse_import(rows, "notes.csv", None, None)) == [
        "row 3.ifname: this device and interface already used by row 2"
    ]
    assert problems_of(toml_doc(CORE + NOTE.format("Te1/0/1") + NOTE.format("Te1/0/2"))) == []


def test_cfg017_a_claim_and_the_plan_find_the_port_by_its_long_name() -> None:
    """CFG-017, META-024: the file says the long name, the device reports the short one.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If the claim misses the port, or renames it.
    """
    store = seeded()
    text = toml_text(store, "GigabitEthernet0/0/1")
    claimed, _ = claim_interface(store.factory, toml_doc(text), "edge1.example.net", "gi 0/0/1",
                                 "cli:netops", CLOCK)  # fmt: skip
    assert claimed.if_name == "Gi0/0/1"
    assert claimed.annotation.sticky
    with store.factory() as uow:
        snapshot = load_snapshot(uow, toml_doc(text))
    (released,), waiting, unchanged = interface_changes(toml_doc(text), snapshot)
    assert (released.name, waiting, unchanged) == ("edge1.example.net Gi0/0/0", (), 1)
    with pytest.raises(ClaimError, match="entry for edge1"):
        claim_interface(store.factory, toml_doc(text), "edge1.example.net", "Gi0/0/2",
                        "cli:netops", CLOCK)  # fmt: skip


def toml_text(store: Seeded, ifname: str) -> str:
    """Write a file with the edge router and one annotation, its interface sticky.

    Args:
        store: The store.
        ifname: The interface, in the form to try.

    Returns:
        str: TOML text.

    Raises:
        None
    """
    return (
        f'[[devices]]\nname = "{store.edge.name}"\naddress = "{store.edge.poll_address}"\n'
        f'[[interface_annotations]]\ndevice = "{store.edge.name}"\nifname = "{ifname}"\n'
        "sticky = true\n"
    )


def test_cfg017_an_import_finds_the_port_by_its_long_name() -> None:
    """CFG-017, META-013: a CSV row names the port in another form than the device does.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If the row waits, or names the port as the row does.
    """
    rows = b"device,ifname,sticky\ncore9,TenGigabitEthernet1/0/1,true\n"
    plan = plan_of(seeded().factory, rows, "notes.csv")
    assert [(change.name, change.details) for change in plan.changes] == [
        ("core9 Te1/0/1", ("sticky: False -> True",))
    ]
    assert plan.waiting == ()


def test_cfg017_a_command_finds_the_port_by_its_long_name() -> None:
    """CFG-017: ``vakr interface annotate`` and ``tag`` take either form, and no blank name.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If another port, or none, is found.
    """
    store = seeded()
    with store.factory() as uow:
        assert find_interface(uow, store.core9, "tengigabitethernet1/0/1").if_name == "Te1/0/1"
        for name in ("Hundredgige1/0/1", " "):
            with pytest.raises(NotFoundError):
                find_interface(uow, store.core9, name)
