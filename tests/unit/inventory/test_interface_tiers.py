"""Three tiers of interfaces, from discovery, files, CSV, and edits (META-007, 011..013, E.42).

Dependencies:
    pytest; the memory metadata adapter; the tests.unit.inventory and query fixtures.

Example:
    $ uv run pytest tests/unit/inventory/test_interface_tiers.py
"""

from dataclasses import replace
from typing import Any

import pytest

from tests.unit.inventory.bulk_fixtures import CLOCK, Seeded, apply_raw, plan_of, plan_text, seeded
from tests.unit.inventory.inventory_fixtures import DAY, T0, add_device, discovery, row
from tests.unit.query.query_testkit import Fleet
from vakr.adapters.memory import memory_uow_factory
from vakr.domain.enums import InterestClass
from vakr.domain.ids import CollectorId, new_id
from vakr.domain.interest import FromDescription
from vakr.domain.interfaces import Interface, InterfaceAnnotation
from vakr.domain.ownership import API_MANAGED
from vakr.inventory.edits.annotations import AnnotationEditor
from vakr.inventory.errors import InventoryError
from vakr.inventory.export_csv import export_csv
from vakr.inventory.export_data import load_export
from vakr.inventory.export_render import export_toml
from vakr.inventory.reads import device_interfaces
from vakr.inventory.service import InventoryService
from vakr.policy.keywords import KeywordSet, packaged_keywords, parse_keywords
from vakr.policy.rules import Policy
from vakr.ports.clock import SystemClock
from vakr.query.catalog_scope import classified

HIGH, PRIMARY, OTHER = InterestClass.HIGH, InterestClass.PRIMARY, InterestClass.SECONDARY
BACKUP = [{"keyword": "BACKUP", "tag": "backup", "interest": "secondary", "sticky": True}]


def test_meta012_discovery_stores_what_the_keywords_say_and_follows_them() -> None:
    """META-012, E.42 #2, #9: a keyword counts, follows the description, yields to a mark.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    factory = memory_uow_factory()
    device = add_device(factory)
    words = KeywordSet(packaged_keywords().keywords + parse_keywords(BACKUP, "k").keywords)
    service = InventoryService(factory, new_id(CollectorId), Policy(), CLOCK, keywords=words)

    def seen(day: int, **aliases: str | None) -> dict[str, Interface]:
        """Discover the device once and read its interfaces.

        Args:
            day: Days after the first discovery.
            **aliases: The description of each interface, ``None`` for unread.

        Returns:
            dict[str, Interface]: The stored interfaces by name.

        Raises:
            None
        """
        rows = [row(n, name, if_alias=a) for n, (name, a) in enumerate(aliases.items(), 1)]
        service.record_discovery(device.id, discovery(rows), T0 + day * DAY)
        with factory() as uow:
            return {i.if_name: i for i in device_interfaces(uow, device.id)}

    first = seen(0, a="WAN uplink", b="ISP backup", c="printer", d=None)
    assert {n: i.from_description for n, i in first.items()} == {
        "a": FromDescription(PRIMARY, is_wan_circuit=True),
        "b": FromDescription(OTHER, sticky=True, is_wan_circuit=True),  # the later keyword wins
        "c": FromDescription(),
        "d": FromDescription(),
    }
    assert [first[n].interest for n in "abcd"] == [PRIMARY, OTHER, OTHER, OTHER]
    assert not any(i.annotation.interest for i in first.values())  # discovery never marks
    with factory() as uow:
        uow.interfaces.update(replace(
            first["a"], annotation=InterfaceAnnotation(interest=OTHER),
        ), writer=API_MANAGED)  # fmt: skip
        uow.commit()
    second = seen(1, a="WAN uplink", b="printer", c="uplink", d=None)
    assert [second[n].interest for n in "abcd"] == [OTHER, OTHER, PRIMARY, OTHER]
    assert second["b"].from_description == FromDescription()
    unchanged = seen(2, a="WAN uplink", b="printer", c=None, d=None)
    assert {n: i.version for n, i in unchanged.items()} == {n: i.version for n, i in second.items()}


@pytest.mark.parametrize(
    ("stored", "change", "marked"),
    [
        (None, {"high_priority": True}, HIGH),
        (OTHER, {"high_priority": True}, HIGH),
        (HIGH, {"high_priority": False}, PRIMARY),
        (PRIMARY, {"high_priority": False}, PRIMARY),
        (OTHER, {"high_priority": False}, OTHER),
        (None, {"high_priority": False}, None),
        (HIGH, {"interest": None}, None),
        (HIGH, {"interest": "secondary"}, OTHER),
        (HIGH, {"interest": "primary", "high_priority": False}, PRIMARY),
        (HIGH, {"sticky": True}, HIGH),
    ],
)
def test_meta011_a_change_of_one_mark(
    stored: InterestClass | None, change: dict[str, Any], marked: InterestClass | None
) -> None:
    """META-011, E.42 #7, #8: what the API and the command make of each change.

    Args:
        stored: The mark before.
        change: The fields that change.
        marked: The mark after.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    iface = fleet.interface(fleet.device("edge1"), "Gi0/0/0",
                            annotation=InterfaceAnnotation(interest=stored))  # fmt: skip
    done = AnnotationEditor(fleet.uow, SystemClock()).annotate(
        iface.id, change, version=None, actor="alice"
    )
    assert done.interface.annotation.interest is marked


@pytest.mark.parametrize("change", [
    {"interest": "primary", "high_priority": True}, {"interest": "high", "high_priority": False},
    {"interest": "low"}, {"interest": None, "high_priority": True},
])  # fmt: skip
def test_meta011_a_change_that_disagrees_is_refused(change: dict[str, Any]) -> None:
    """E.42 #7: ``high_priority`` and ``interest`` must say the same; only three tiers exist.

    Args:
        change: The fields that change.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    iface = fleet.interface(fleet.device("edge1"), "Gi0/0/0")
    with pytest.raises(InventoryError):
        AnnotationEditor(fleet.uow, SystemClock()).annotate(
            iface.id, change, version=None, actor="alice"
        )


def _ports(store: Seeded) -> dict[str, Interface]:
    """Read the edge router's interfaces.

    Args:
        store: The seeded store.

    Returns:
        dict[str, Interface]: By name.

    Raises:
        None
    """
    with store.factory() as uow:
        return {i.if_name: i for i in device_interfaces(uow, store.edge.id)}


def test_meta010_marks_survive_an_export_and_an_import() -> None:
    """META-010, E.42 #12: every mark, "not marked" among them, in CSV and TOML.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    store = seeded()
    head = "device,ifname,interest\n"
    apply_raw(store.factory, (head + "edge1.example.net,Gi0/0/1,secondary\n"
                              "edge1.example.net,Gi0/0/2,primary\n").encode(), "n.csv")  # fmt: skip
    marks = {n: i.annotation.interest for n, i in _ports(store).items()}
    assert marks == {"Gi0/0/0": HIGH, "Gi0/0/1": OTHER, "Gi0/0/2": PRIMARY}
    with store.factory() as uow:
        found = load_export(uow, "all", unannotated=True)
    table = export_csv(found, "annotations")
    cells = [line.split(",") for line in table.splitlines()]
    at = cells[0].index("interest")
    assert {c[1]: c[at] for c in cells[1:]} == {
        "Gi0/0/0": "high", "Gi0/0/1": "secondary", "Gi0/0/2": "primary", "Te1/0/1": ""}  # fmt: skip
    assert plan_text(store.factory, table.encode(), "n.csv") == ["n.csv: no changes"]
    toml = export_toml(found, None)
    assert [line for line in toml.splitlines() if line.startswith("interest")] == [
        'interest = "high"', 'interest = "secondary"', 'interest = "primary"']  # fmt: skip
    assert plan_text(store.factory, toml.encode(), "n.toml") == ["n.toml: no changes"]


@pytest.mark.parametrize("column", ["interest", "high_priority"])
def test_e38_an_empty_or_false_cell_removes_the_mark(column: str) -> None:
    """E.38, E.42 #7, #12: a file states the result, so both mean "not marked".

    Args:
        column: The column of the import.

    Returns:
        None

    Raises:
        None
    """
    store = seeded()
    row_of = "device,ifname,{}\nedge1.example.net,Gi0/0/2,{}\n"
    apply_raw(store.factory, row_of.format("interest", "high").encode(), "n.csv")
    cell = "false" if column == "high_priority" else ""
    raw = row_of.format(column, cell).encode()
    (change,) = plan_of(store.factory, raw, "n.csv").changes
    assert change.details == ("interest: high -> none",)
    apply_raw(store.factory, raw, "n.csv")
    assert _ports(store)["Gi0/0/2"].annotation.interest is None


def test_meta013_a_mark_of_other_is_a_classification() -> None:
    """META-013, E.42 #6: an interface marked Other leaves the "not yet classified" list.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    iface = fleet.interface(fleet.device("edge1"), "Gi0/0/0")
    assert not classified(iface)
    assert classified(replace(iface, annotation=InterfaceAnnotation(interest=OTHER)))
