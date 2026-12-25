"""Device list freshness and collector filters; a device's interfaces by interest (12.3, UI-017).

12.3 requires the device list to filter by freshness and by collector. The
API takes ``freshness`` (repeatable: ``fresh``, ``stale``, ``never``) and
``collector`` (a collector UUID: devices that position has evidence for),
beside the bucket and grouping filters, and ``counts`` follow the filter.
UI-017 shows a device's Primary interfaces, High priority among them, in full and pages
through the others: ``interest`` filters a device's interface list.

Dependencies:
    tests.unit.api.api_testkit, tests.unit.query.query_testkit.

Example:
    $ uv run pytest tests/unit/api/test_api_device_filters.py
"""

from collections import Counter
from dataclasses import replace

from tests.unit.api.api_testkit import ApiKit
from vakr.domain.enums import AdminState, IcmpState, InterestClass, SnmpState
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.domain.users import Role
from vakr.query import DeviceListRequest, FreshnessFilter, StateFilter
from vakr.query.listing import freshness_of, state_of


def names(client: object, **params: object) -> list[str]:
    """List the device names one filtered request answers.

    Args:
        client: The test client.
        **params: Query parameters.

    Returns:
        list[str]: Names in the answer's order.

    Raises:
        None
    """
    answer = client.get("/api/v1/devices", params=params)  # ty: ignore[missing-attribute]
    assert answer.status_code == 200
    return [row["name"] for row in answer.json()["rows"]]


def test_12_3_freshness_filter_keeps_fresh_stale_or_never_observed() -> None:
    """12.3: ``freshness`` selects by the newest evidence's E.3 class, or no evidence at all.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = ApiKit.create()
    fleet = kit.fleet
    fleet.poll(fleet.device("fresh1"), ago=30)
    fleet.poll(fleet.device("old1"), ago=900)
    fleet.device("new1")
    client = kit.socket_client(Role.OPERATOR)
    assert names(client, freshness="fresh") == ["fresh1"]
    assert names(client, freshness="stale") == ["old1"]
    assert names(client, freshness="never") == ["new1"]
    assert sorted(names(client, freshness=["fresh", "never"])) == ["fresh1", "new1"]
    bad = client.get("/api/v1/devices", params={"freshness": "recent"})
    assert bad.status_code == 422
    assert bad.json()["fields"][0]["field"] == "freshness.0"


def test_12_3_collector_filter_keeps_devices_that_position_has_evidence_for() -> None:
    """12.3, MPOS-008: ``collector`` keeps devices with evidence from that position only.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = ApiKit.create(positions=("east", "west"))
    fleet = kit.fleet
    fleet.poll(fleet.device("both"), position="east")
    with fleet.uow() as uow:
        both = uow.devices.get_by_name("both")
    assert both is not None
    fleet.poll(both, position="west")
    fleet.poll(fleet.device("eastonly"), position="east")
    fleet.poll(fleet.device("westonly"), position="west")
    client = kit.socket_client(Role.OPERATOR)
    east, west = fleet.collectors["east"].id, fleet.collectors["west"].id
    assert sorted(names(client, collector=str(east))) == ["both", "eastonly"]
    assert sorted(names(client, collector=str(west))) == ["both", "westonly"]
    counts = client.get("/api/v1/devices", params={"collector": str(west)}).json()["counts"]
    assert sum(counts.values()) == 2


def test_freshness_of_classifies_rows_and_requests_default_to_no_filter() -> None:
    """12.3: a row without evidence is ``never``; a plain request filters nothing.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = ApiKit.create()
    kit.fleet.device("dark")
    view = kit.context.overview.device_list(DeviceListRequest())
    assert [freshness_of(r) for r in view.rows] == [FreshnessFilter.NEVER]
    assert DeviceListRequest().freshness == frozenset()
    assert DeviceListRequest().collector is None


def test_e62_7_each_state_of_the_overview_opens_the_devices_that_it_counts() -> None:
    """E.62 #7, UI-008: ``state`` puts each device in one figure, and the counts follow it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = ApiKit.create()
    fleet = kit.fleet
    fleet.poll(fleet.device("dead"), icmp=IcmpState.UNREACHABLE, snmp=SnmpState.TIMEOUT)
    fleet.poll(fleet.device("lossy"), icmp=IcmpState.IMPAIRED)
    fleet.poll(fleet.device("deaf"), snmp=SnmpState.TIMEOUT)
    fleet.poll(fleet.device("old"), ago=900)
    fleet.poll(fleet.device("worked-on", own_admin_state=AdminState.MAINTENANCE))
    fleet.device("off", own_admin_state=AdminState.DISABLED)
    fleet.poll(fleet.device("well"))
    client = kit.socket_client(Role.OPERATOR)
    found = {state.value: names(client, state=state.value) for state in StateFilter}
    assert {state: sorted(rows) for state, rows in found.items()} == {
        "down": ["dead"], "degraded": ["deaf", "lossy"], "unknown": ["old"],
        "maintenance": ["worked-on"], "ok": ["well"], "not_polled": ["off"],
    }  # fmt: skip
    counted = Counter[StateFilter]()
    by_label = {r.status.label: r.status
                for r in kit.context.overview.device_list(DeviceListRequest()).rows}  # fmt: skip
    for s in client.get("/api/v1/overview").json()["devices"]["by_status"]:
        counted[state_of(by_label[s["label"]])] += s["count"]
    assert counted == {StateFilter(state): len(rows) for state, rows in found.items()}
    both = client.get("/api/v1/devices", params={"state": ["down", "unknown"]}).json()
    assert both["counts"] == {"attention": 2, "active": 0, "offline": 0}
    # Latency against usual takes the same filters (E.60 #5).
    slow = client.get("/api/v1/latency", params={"state": "down"}).json()
    assert [row["name"] for row in slow["rows"]] == ["dead"]
    bad = client.get("/api/v1/devices", params={"state": "purple"})
    assert (bad.status_code, bad.json()["fields"][0]["field"]) == (422, "state.0")


def test_ui017_a_device_lists_its_interfaces_by_interest_in_priority_order() -> None:
    """UI-017, E.42 #4, #5: ``primary`` finds High priority too; lists run by rank.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = ApiKit.create()
    fleet = kit.fleet
    core = fleet.device("core")
    fleet.interface(core, "Gi1", if_index=1)
    fleet.interface(core, "Gi2", if_index=2, annotation=InterfaceAnnotation(sticky=True))
    primary = InterfaceAnnotation(interest=InterestClass.PRIMARY)
    fleet.interface(core, "Te1", if_index=3, annotation=primary)
    fleet.interface(core, "Te2", if_index=4, annotation=replace(primary, is_wan_circuit=True))
    high = InterfaceAnnotation(interest=InterestClass.HIGH)
    fleet.interface(core, "Te9", if_index=5, annotation=high)
    client = kit.socket_client(Role.OPERATOR)
    url = f"/api/v1/devices/{core.id}/interfaces"

    def listed(**params: str) -> list[str]:
        """Name the interfaces one request lists.

        Args:
            **params: Query parameters.

        Returns:
            list[str]: Names in order.

        Raises:
            None
        """
        return [r["ref"]["name"] for r in client.get(url, params=params).json()["rows"]]

    assert listed(interest="high") == ["Te9"]
    assert listed(interest="primary") == ["Te9", "Te2", "Te1"]
    assert listed(interest="secondary") == ["Gi2", "Gi1"]
    assert listed() == ["Te9", "Te2", "Te1", "Gi2", "Gi1"]
    assert client.get(url, params={"interest": "tertiary"}).status_code == 422
