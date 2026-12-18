"""Ignored interfaces: out of the poll plan, set many at once, never on a circuit (META-011, E.45).

An Ignored interface leaves the poll plan, so it gets no counters and no status
records, and comes back with the same identity when its Ignore is cleared
(E.45 #17). ``set_tiers`` changes many interfaces of one device all or
nothing, with one audit event each (E.45 #20, #21, #23). An interface that
carries a circuit is refused by every way in: the file's entry, an edit, the
bulk change; and hirdir's circuit takes an Ignore back (E.45 #19).

Dependencies:
    pytest; the memory metadata adapter; tests.unit.inventory fixtures.

Example:
    $ uv run pytest tests/unit/inventory/test_ignored_interfaces.py
"""

from collections.abc import Sequence
from typing import Any

import pytest

from tests.contract import contract_samples as samples
from tests.unit.inventory.inventory_fixtures import DAY, T0, add_device, discovery, row
from tests.unit.inventory.test_source_landings import circuit
from vakr.adapters.memory import memory_uow_factory
from vakr.domain.enums import InterestClass
from vakr.domain.errors import NotFoundError, ValidationError
from vakr.domain.ids import CollectorId, InterfaceId, new_id
from vakr.domain.interfaces import IGNORE_REFUSED, Interface, InterfaceAnnotation
from vakr.domain.inventory import Device
from vakr.domain.paging import PageRequest
from vakr.inventory.edits.annotation_fields import parse_annotation
from vakr.inventory.edits.annotation_tiers import MAX_TIER_INTERFACES, set_tiers
from vakr.inventory.edits.annotations import AnnotationEditor
from vakr.inventory.edits.ownership import FileManagedError
from vakr.inventory.errors import InventoryError
from vakr.inventory.model import FILE_OWNER
from vakr.inventory.reads import device_interfaces
from vakr.inventory.service import InventoryService
from vakr.inventory.source.circuit_notes import annotation
from vakr.inventory.source.landings import landings
from vakr.inventory.source.records import Port
from vakr.policy.rules_parse import parse_policy
from vakr.ports.clock import ManualClock
from vakr.ports.metadata import MetadataUnitOfWorkFactory

HIGH, PRIMARY, OTHER, IGNORED = InterestClass
CLOCK = ManualClock(T0 + DAY)


def _world() -> tuple[MetadataUnitOfWorkFactory, InventoryService, Device, list[Interface]]:
    """Discover a device with three up/up ports.

    Args:
        None

    Returns:
        tuple: The factory, the service, the device, and its interfaces by ifIndex.

    Raises:
        None
    """
    factory = memory_uow_factory()
    service = InventoryService(factory, new_id(CollectorId), parse_policy({}), ManualClock(T0))
    device = add_device(factory)
    rows = [row(n, f"Gi0/0/{n}") for n in (1, 2, 3)]
    service.record_discovery(device.id, discovery(rows), T0)
    with factory() as uow:
        found = sorted(device_interfaces(uow, device.id), key=lambda i: i.if_index or 0)
    return factory, service, device, found


def _set(factory: MetadataUnitOfWorkFactory, device: Device, ports: Sequence[Interface],
         tier: InterestClass | None) -> tuple[list[InterfaceId], list[InterfaceId]]:  # fmt: skip
    """Set a tier with ``set_tiers`` as an admin would.

    Args:
        factory: Opens units of work.
        device: The device.
        ports: The interfaces.
        tier: The tier, or ``None`` to clear Ignore.

    Returns:
        tuple: The changed and the unchanged interfaces.

    Raises:
        None
    """
    done = set_tiers(factory, CLOCK, device.id, [p.id for p in ports], tier, actor="adam")
    return list(done.changed), list(done.unchanged)


def _marks(factory: MetadataUnitOfWorkFactory, device: Device) -> dict[str, Any]:
    """Return each interface's mark by name.

    Args:
        factory: Opens units of work.
        device: The device.

    Returns:
        dict[str, Any]: ``ifName`` to the mark.

    Raises:
        None
    """
    with factory() as uow:
        return {i.if_name: i.annotation.interest for i in device_interfaces(uow, device.id)}


def test_meta011_an_ignored_interface_leaves_the_plan_and_comes_back() -> None:
    """META-011, E.45 #17: no counters and no status checks, then the same identity again.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    factory, service, device, ports = _world()
    assert _set(factory, device, ports[1:2], IGNORED) == ([ports[1].id], [])
    plan = service.poll_plan(device.id)
    assert plan is not None
    assert [(p.if_index, p.interface_id) for p in plan.interfaces] == [
        (1, ports[0].id), (3, ports[2].id)]  # fmt: skip
    assert _set(factory, device, ports[1:2], None) == ([ports[1].id], [])
    back = service.poll_plan(device.id)
    assert back is not None
    again = back.interfaces[1]
    assert (again.if_index, again.interface_id, again.collect, again.check_status) == (
        2, ports[1].id, True, True)  # fmt: skip
    rediscovered = service.record_discovery(device.id, discovery([row(2, "Gi0/0/2")]), T0 + DAY)
    assert [p.interface_id for p in rediscovered.interfaces] == [ports[1].id]


def test_e45_a_tier_change_is_all_or_nothing_with_an_event_each() -> None:
    """META-011, SEC-018, E.45 #20, #21, #23: set, clear Ignore, and the audit actions.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    factory, _service, device, ports = _world()
    assert _set(factory, device, ports[:1], HIGH) == ([ports[0].id], [])
    assert _set(factory, device, ports[1:], IGNORED) == ([ports[1].id, ports[2].id], [])
    assert _set(factory, device, ports[1:], IGNORED) == ([], [ports[1].id, ports[2].id])
    changed, same = _set(factory, device, ports, None)  # clears Ignore, keeps High
    assert (changed, same) == ([ports[1].id, ports[2].id], [ports[0].id])
    assert _marks(factory, device) == {"Gi0/0/1": HIGH, "Gi0/0/2": None, "Gi0/0/3": None}
    with factory() as uow:
        events = uow.audit.list_page(PageRequest(20)).items
    assert sorted(e.action for e in events if e.action.startswith("interface.")) == [
        "interface.annotate", "interface.ignore", "interface.ignore", "interface.unignore",
        "interface.unignore"]  # fmt: skip
    assert any(e.summary.endswith("Gi0/0/2: interest: none -> ignored") for e in events), [
        e.summary for e in events]  # fmt: skip


def test_e45_a_tier_change_names_what_it_refuses_and_changes_nothing() -> None:
    """META-008, E.45 #19, #20: bounds, a file's interface, a circuit, another device's.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    factory, _service, device, ports = _world()
    with factory() as uow:
        claimed = uow.interfaces.add(samples.interface(device.id, "Gi0/0/9", if_index=9,
                                                       managed_by=FILE_OWNER))  # fmt: skip
        uow.commit()
    ports = [*ports[:2], claimed]
    AnnotationEditor(factory, CLOCK).annotate(ports[1].id, {"wan_circuit": True}, version=None,
                                              actor="adam")  # fmt: skip
    with pytest.raises(FileManagedError) as owned:
        _set(factory, device, ports, OTHER)
    assert owned.value.fields == ("interfaces[2]",)
    with pytest.raises(InventoryError) as wan:
        _set(factory, device, ports[:2], IGNORED)
    assert [(i.path, i.reason) for i in wan.value.issues] == [
        ("interfaces[1]", f"edge1.example.net Gi0/0/2: {IGNORE_REFUSED}")]  # fmt: skip
    assert set(_marks(factory, device).values()) == {None}
    with pytest.raises(ValidationError, match=f"name 1 to {MAX_TIER_INTERFACES} interfaces"):
        set_tiers(factory, CLOCK, device.id, [new_id(InterfaceId) for _ in range(1_001)], OTHER,
                  actor="adam")  # fmt: skip
    with pytest.raises(ValidationError, match="named twice"):
        _set(factory, device, [ports[0], ports[0]], OTHER)
    other = add_device(factory, "edge2.example.net")
    with pytest.raises(NotFoundError):
        _set(factory, other, ports[:1], OTHER)


def test_meta011_an_edit_or_a_file_entry_never_ignores_a_circuit() -> None:
    """META-007, META-011, E.45 #19: the edit and the file's entry name ``interest``.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    factory, _service, _device, ports = _world()
    editor = AnnotationEditor(factory, CLOCK)
    editor.annotate(ports[0].id, {"carrier": "Example Carrier"}, version=None, actor="adam")
    with pytest.raises(InventoryError) as edit:
        editor.annotate(ports[0].id, {"interest": "ignored"}, version=None, actor="adam")
    assert [(i.path, i.reason) for i in edit.value.issues] == [("interest", IGNORE_REFUSED)]
    with pytest.raises(InventoryError) as entry:
        parse_annotation({"interest": "ignored", "wan_circuit": True}, "interface_annotations[0]")
    assert [i.reason for i in entry.value.issues] == [IGNORE_REFUSED]
    assert parse_annotation({"interest": "ignored"}).interest is IGNORED
    assert editor.annotate(ports[1].id, {"interest": "ignored"}, version=None,
                           actor="adam").interface.interest is IGNORED  # fmt: skip


def test_meta016_a_circuit_from_hirdir_takes_back_an_ignore() -> None:
    """META-016, E.45 #19: hirdir's circuit lands on an Ignored interface, which is polled again.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    (landed,), _ = landings([circuit("0193a8e2-6c1f-7a10-8b2c-3d4e5f00c001", Port("d1", "Gi1"))])
    now = annotation(InterfaceAnnotation(interest=IGNORED, sticky=True), landed)
    assert (now.interest, now.sticky, now.is_wan_circuit) == (None, True, True)
    kept = annotation(InterfaceAnnotation(interest=HIGH), landed)
    assert kept.interest is HIGH
