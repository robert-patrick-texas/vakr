"""Search hits say what is retired, and a count is the one of the page behind it (E.73 #5, 12.1).

Dependencies:
    pytest; the fleet of ``query_testkit``.

Example:
    $ uv run pytest tests/unit/query/test_search_retired.py
"""

from collections import Counter
from dataclasses import replace

from tests.unit.query.history_testkit import UTC_SETTINGS, catalog
from tests.unit.query.query_testkit import Fleet
from tests.unit.query.region_testkit import regional_fleet
from vakr.domain.enums import AdminState, InterfaceLifecycle
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.query.catalog import CatalogQueries
from vakr.query.catalog_order import InterfaceListRequest
from vakr.query.catalog_scope import InterfaceScope
from vakr.query.settings import QueryLimits


def _circuit(carrier: str, circuit: str) -> InterfaceAnnotation:
    """Describe one circuit.

    Args:
        carrier: Its carrier.
        circuit: The carrier's circuit ID.

    Returns:
        InterfaceAnnotation: The annotation.

    Raises:
        None
    """
    return InterfaceAnnotation(is_wan_circuit=True, carrier=carrier, carrier_circuit_id=circuit)


def _fleet() -> Fleet:
    """Build a live device and a retired one, with circuits of two carriers.

    Args:
        None

    Returns:
        Fleet: The fleet.

    Raises:
        None
    """
    fleet = Fleet()
    live = fleet.device("find-core1")
    gone = fleet.device("find-old1", own_admin_state=AdminState.RETIRED)
    ports = (
        (live, "Gi0/0/1", _circuit("Acme", "CKT-1"), InterfaceLifecycle.ACTIVE),
        (live, "Gi0/0/2", _circuit("ACME", "CKT-2"), InterfaceLifecycle.ACTIVE),
        (live, "Gi0/0/3", _circuit("Acme", "CKT-3"), InterfaceLifecycle.RETIRED),
        (gone, "Gi0/0/1", _circuit("Acme", "CKT-5"), InterfaceLifecycle.ACTIVE),
        (gone, "Gi0/0/2", _circuit("Acme Old", "CKT-6"), InterfaceLifecycle.ACTIVE),
        (gone, "Gi0/0/3", _circuit("Acme Old", "CKT-7"), InterfaceLifecycle.ACTIVE),
    )  # fmt: skip
    for device, name, annotation, lifecycle in ports:
        fleet.interface(device, name, if_type=6, annotation=annotation, lifecycle=lifecycle)
    return fleet


def test_e73_5_a_retired_device_port_and_circuit_say_so() -> None:
    """E.73 #5, 12.1, 7.5: found for their history, and marked; a port goes with its device.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    service = catalog(_fleet())
    found = {h.label: h.retired for h in service.search("find-").hits if h.kind.value == "device"}
    assert found == {"find-core1": False, "find-old1": True}
    ports = [h for h in service.search("gi0/0/").hits if h.kind.value == "interface"]
    assert {h.label: h.retired for h in ports} == {
        "find-core1 Gi0/0/1": False, "find-core1 Gi0/0/2": False, "find-core1 Gi0/0/3": True,
        "find-old1 Gi0/0/1": True, "find-old1 Gi0/0/2": True, "find-old1 Gi0/0/3": True,
    }  # fmt: skip
    circuits = {h.label: h.retired for h in service.search("ckt-").hits}
    assert circuits == {"CKT-1": False, "CKT-2": False, "CKT-3": True,
                        "CKT-5": True, "CKT-6": True, "CKT-7": True}  # fmt: skip


def test_e73_5_a_carriers_count_is_that_of_the_list_behind_it() -> None:
    """E.73 #5, UI-009: a retired port counts only where the hit's link asks for retired ones.

    Two spellings that differ in case alone are one carrier.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    service = catalog(_fleet())
    hits = [h for h in service.search("acme").hits if h.kind.value == "carrier"]
    assert [(h.label, h.detail, h.retired) for h in hits] == [
        ("Acme", "2 interfaces", False),
        ("Acme Old", "2 retired interfaces", True),
    ]
    for hit in hits:
        scope = InterfaceScope(carrier=hit.label, include_retired=hit.retired)  # the page's link
        listed = service.interface_list(InterfaceListRequest(scope=scope))
        assert hit.detail.split()[0] == str(listed.total)


def test_e73_5_a_retired_site_and_region_say_so() -> None:
    """E.73 #5, META-014: a retired place is marked, and the ones beside it are not.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, _ = regional_fleet()
    hits = catalog(fleet).search("emea >").hits
    assert {h.label for h in hits if h.retired} == {"Old", "Closed"}
    assert {h.label for h in hits if not h.retired} == {"Central", "Lab", "Paris"}


def test_e73_5_the_totals_count_what_a_cut_leaves_out() -> None:
    """E.73 #5, E.29: with more hits than asked for, the totals are those of every match.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    found = catalog(_fleet()).search("gi0/0/", 2)
    assert Counter(h.kind.value for h in found.hits) == {"interface": 2}
    assert (dict(found.totals)["interface"], found.truncated) == (6, True)
    assert not found.partial


def test_e73_5_a_search_of_a_part_of_the_inventory_says_so() -> None:
    """E.73 #5, E.29: the totals are then of what was read, also where a kind is cut.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = _fleet()
    settings = replace(UTC_SETTINGS, limits=QueryLimits(max_interfaces_counted=4))
    service = CatalogQueries(fleet.uow, None, settings, fleet.clock)
    for text, per_kind in (("gi0/0/", 2), ("gi0/0/", 50), ("no such thing", 50), (" ", 50)):
        found = service.search(text, per_kind)
        assert (found.partial, found.truncated) == (True, True), (text, per_kind)
