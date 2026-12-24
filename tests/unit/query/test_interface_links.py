"""The state of a port on every page: word, level, since when, last traffic (E.56 #1 to #7, #12).

Dependencies:
    pytest; tests.unit.query.query_testkit.

Example:
    $ uv run pytest tests/unit/query/test_interface_links.py
"""

from datetime import datetime, timedelta
from typing import Any

import pytest

from tests.contract import contract_samples as samples
from tests.unit.query.query_testkit import NOW, Fleet
from vakr.adapters.memory.telemetry_changes import MemoryChangeQuery
from vakr.domain.enums import (
    AdminState,
    IcmpState,
    IfAdminStatus,
    IfOperStatus,
    InterestClass,
    InterfaceLifecycle,
)
from vakr.domain.errors import StorageError
from vakr.domain.interfaces import Interface, InterfaceAnnotation
from vakr.domain.inventory import Device
from vakr.query.catalog import CatalogQueries
from vakr.query.detail_views import InterfaceRow, LinkView

HIGH = InterfaceAnnotation(interest=InterestClass.HIGH)
UP: dict[str, Any] = {"admin_status": IfAdminStatus.UP, "oper_status": IfOperStatus.UP}
MINUTE, HOUR, DAY = 60, 3600, 86400


def ago(seconds: float) -> datetime:
    """Return a time before ``NOW``.

    Args:
        seconds: Seconds before it.

    Returns:
        datetime: The time.

    Raises:
        None
    """
    return NOW - timedelta(seconds=seconds)


def port(fleet: Fleet, device: Device, name: str, *, down_for: float | None = None,
         traffic: float | None = None, **fields: Any) -> Interface:  # fmt: skip
    """Add a port that is up, or that went down some time ago after its last traffic.

    Args:
        fleet: The stores.
        device: Its device.
        name: Its name.
        down_for: Seconds since it went down; ``None`` for a port that is up.
        traffic: Seconds since its last sample with traffic, if it has one.
        **fields: Interface fields, and ``admin_status`` of its status record.

    Returns:
        Interface: The port.

    Raises:
        None
    """
    admin = fields.pop("admin_status", IfAdminStatus.UP)
    if down_for is not None:
        fields = {
            "lifecycle": InterfaceLifecycle.INACTIVE,
            "inactive_since": ago(down_for),
        } | fields
    iface = fleet.interface(device, name, **fields)
    if traffic is not None:
        fleet.sample(iface, ago=traffic, **UP)
    if down_for is not None:
        fleet.write(samples.status(device.id, iface.id, fleet.collectors["east"].id, ago(down_for),
                                   admin_status=admin, baseline=False))  # fmt: skip
    return iface


def links(fleet: Fleet, name: str = "core1") -> dict[str, LinkView]:
    """Return each port's state as the device page shows it.

    Args:
        fleet: The stores.
        name: The device.

    Returns:
        dict[str, LinkView]: By interface name.

    Raises:
        LookupError: If there is no such device.
    """
    view = fleet.queries().device_detail(name)
    if view is None:
        raise LookupError(name)
    return {r.name: r.link for r in view.interfaces}


def told(link: LinkView) -> tuple[str, str]:
    """Return the word and the level.

    Args:
        link: The state.

    Returns:
        tuple[str, str]: Both.

    Raises:
        None
    """
    return link.word.value, link.level.value


def test_e56_2_a_watched_port_grows_quiet_from_red_to_gray() -> None:
    """E.56 #1, #2, #5, #6: word, level by last traffic, since when, and the last traffic's time.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    core = fleet.device("core1")
    fleet.poll(core)
    port(fleet, core, "Gi1", traffic=30, annotation=HIGH)
    for n, quiet in enumerate((50 * MINUTE, 5 * HOUR, 5 * DAY, 12 * DAY), 2):
        port(fleet, core, f"Gi{n}", down_for=quiet - 30, traffic=quiet, annotation=HIGH)
    port(fleet, core, "Gi6", down_for=20 * DAY, annotation=HIGH)
    found = links(fleet)
    assert [told(found[f"Gi{n}"]) for n in range(1, 7)] == [
        ("Up", "good"), ("Down", "error"), ("Down", "warning"), ("Down", "attention"),
        ("Down", "neutral"), ("Down", "neutral")]  # fmt: skip
    assert (found["Gi1"].since, found["Gi1"].last_traffic_at) == (None, ago(30))
    lost = found["Gi2"]
    assert (lost.since, lost.last_traffic_at) == (ago(50 * MINUTE - 30), ago(50 * MINUTE))
    assert lost.reason is None
    never = found["Gi6"]
    assert (never.last_traffic_at, never.since) == (None, ago(20 * DAY))
    assert never.reason == "last traffic not known: no stored sample shows any"


def test_e56_3_the_watched_ports_are_high_primary_sticky_and_wan() -> None:
    """E.56 #3: another port that is down has no color; one that a person shut is gray or plain.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    core = fleet.device("core1")
    fleet.poll(core)
    marks = {
        "high": HIGH,
        "primary": InterfaceAnnotation(interest=InterestClass.PRIMARY),
        "sticky": InterfaceAnnotation(sticky=True),
        "wan": InterfaceAnnotation(is_wan_circuit=True),
        "other": InterfaceAnnotation(),
    }
    for name, mark in marks.items():
        port(fleet, core, name, down_for=60, traffic=90, annotation=mark)
        port(fleet, core, f"{name} shut", down_for=60, traffic=90, annotation=mark,
             admin_status=IfAdminStatus.DOWN)  # fmt: skip
    found = links(fleet)
    for name in ("high", "primary", "sticky", "wan"):
        assert told(found[name]) == ("Down", "error"), name
        assert told(found[f"{name} shut"]) == ("Admin down", "neutral"), name
    assert told(found["other"]) == ("Down", "none")
    assert told(found["other shut"]) == ("Admin down", "none")
    assert found["other"].last_traffic_at == ago(90)  # the facts stay, without a color


def test_e56_4_a_device_that_gives_no_answer_makes_its_ports_unknown() -> None:
    """E.56 #4, invariant 2: never "Down" from an old record, and the reason says why.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    for name in ("silent", "never", "answers"):
        device = fleet.device(name)
        port(fleet, device, "Gi1", down_for=HOUR, traffic=HOUR + 60, annotation=HIGH)
        port(fleet, device, "Gi2", traffic=600, annotation=HIGH)
        if name != "never":
            fleet.poll(device, ago=600 if name == "silent" else 30)
    fleet.poll(fleet.device("dead"), icmp=IcmpState.UNREACHABLE, snmp=None)
    silent, never, answers = (links(fleet, n) for n in ("silent", "never", "answers"))
    assert told(silent["Gi1"]) == ("Unknown", "neutral")
    assert silent["Gi1"].reason == "the device gives no SNMP answer; the last one was 9 min ago"
    assert silent["Gi1"].last_traffic_at == ago(HOUR + 60)
    assert never["Gi1"].reason == "the device has given no SNMP answer"
    assert told(answers["Gi1"]) == ("Down", "warning")
    assert (told(answers["Gi2"]), answers["Gi2"].reason) == (
        ("Unknown", "neutral"), "no fresh reading of this interface")  # fmt: skip


@pytest.mark.parametrize(
    ("device", "interface", "reason"),
    [
        ({"own_admin_state": AdminState.PING}, {}, "Ping: SNMP not polled"),
        ({"own_admin_state": AdminState.DISABLED}, {}, "the device is disabled: not polled"),
        ({}, {"if_index": None}, "not found at the last discovery"),
        ({}, {"annotation": InterfaceAnnotation(interest=InterestClass.IGNORED)},
         "ignored: not polled"),
    ],
)  # fmt: skip
def test_e56_4_what_vakr_does_not_poll_is_unknown(
    device: dict[str, Any], interface: dict[str, Any], reason: str
) -> None:
    """E.56 #4: a port that vakr does not poll keeps no old state.

    Args:
        device: The device's fields.
        interface: The port's fields.
        reason: The expected reason.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    core = fleet.device("core1", **device)
    fleet.poll(core)
    port(fleet, core, "Gi1", down_for=HOUR, traffic=HOUR + 60, **interface)
    link = links(fleet)["Gi1"]
    assert (told(link), link.reason) == (("Unknown", "neutral"), reason)


def test_e3_a_policys_longer_interval_keeps_a_port_known_between_polls() -> None:
    """E.3, E.56 #4: polled every 5 minutes by a rule, a port is not Unknown after 4 of them.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    core, east = fleet.device("core1"), fleet.collectors["east"].id
    at = ago(4 * MINUTE)
    poll = samples.poll(core.id, east, at, effective_interval_s=300, configured_interval_s=300)
    fleet.write(poll, samples.snmp(core.id, east, at, poll_id=poll.poll_id))
    up = fleet.interface(core, "Gi1", annotation=HIGH)
    fleet.write(samples.sample(core.id, up.id, east, at, poll_id=poll.poll_id, **UP))
    port(fleet, core, "Gi2", down_for=HOUR, traffic=HOUR + 60, annotation=HIGH)
    found = links(fleet)
    assert (told(found["Gi1"]), told(found["Gi2"])) == (("Up", "good"), ("Down", "warning"))


def test_e56_5_a_first_record_after_a_start_proves_no_change() -> None:
    """E.56 #5, #1: without a lifecycle's start, only a changed record gives a time.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    core, east = fleet.device("core1"), fleet.collectors["east"].id
    fleet.poll(core)
    first, changed, vague = (fleet.interface(core, f"Gi{n}") for n in range(1, 4))
    fleet.write(
        samples.status(core.id, first.id, east, ago(HOUR)),
        samples.status(core.id, changed.id, east, ago(HOUR), baseline=False),
        samples.status(core.id, vague.id, east, ago(HOUR), oper_status=IfOperStatus.UNKNOWN),
    )
    found = links(fleet)
    assert (found["Gi1"].word.value, found["Gi1"].since) == ("Down", None)
    assert found["Gi1"].reason is not None
    assert found["Gi1"].reason.startswith("since when is not known; ")
    assert found["Gi2"].since == ago(HOUR)
    assert found["Gi3"].reason == "the device did not give the status"


def test_e56_12_one_read_gives_a_page_of_many_devices(monkeypatch: pytest.MonkeyPatch) -> None:
    """E.56 #7, #12: the list says what the device page says, with one read for the page.

    Args:
        monkeypatch: Counts the reads.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    for d in range(3):
        device = fleet.device(f"sw{d}")
        fleet.poll(device)
        for n in range(4):
            port(fleet, device, f"Gi{n}", down_for=60, traffic=90, annotation=HIGH)
    reads, real = [], MemoryChangeQuery.link_marks

    def counted(self: MemoryChangeQuery, *args: Any, **kwargs: Any) -> Any:
        """Count a read and make it.

        Args:
            self: The query.
            *args: As ``link_marks``.
            **kwargs: As ``link_marks``.

        Returns:
            Any: Its marks.

        Raises:
            None
        """
        reads.append(args)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(MemoryChangeQuery, "link_marks", counted)
    view = CatalogQueries(fleet.uow, fleet.telemetry, clock=fleet.clock).interface_list()
    rows: list[InterfaceRow] = [r.current for r in view.rows]
    assert (len(rows), len(reads)) == (12, 1)
    assert {told(r.link) for r in rows} == {("Down", "error")}
    assert {r.state.value for r in rows} == {"up/down"}  # the pair stays in its own field


def test_13_4_telemetry_trouble_makes_a_port_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    """13.4, invariant 2: a store that cannot be read is no lost link.

    Args:
        monkeypatch: Breaks the read.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    core = fleet.device("core1")
    fleet.poll(core)
    port(fleet, core, "Gi1", down_for=60, traffic=90)

    def broken(*_args: object, **_kwargs: object) -> None:
        """Fail as a store does.

        Args:
            *_args: Ignored.
            **_kwargs: Ignored.

        Returns:
            None

        Raises:
            StorageError: Always.
        """
        raise StorageError("disk I/O error", retryable=True)

    monkeypatch.setattr(MemoryChangeQuery, "link_marks", broken)
    link = links(fleet)["Gi1"]
    assert (told(link), link.reason) == (
        ("Unknown", "neutral"), "telemetry unreadable: disk I/O error")  # fmt: skip
    offline = fleet.queries(telemetry=False).device_detail("core1")
    assert offline is not None
    assert offline.interfaces[0].link.reason == "no telemetry database yet"
