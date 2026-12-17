"""What the views, the report to hirdir and the gaps report say of a Ping device (META-025, E.44).

A Ping device is polled with ICMP alone. Its label is its ICMP result with
"Ping: " before it, its SNMP data is missing by intent (never zero, never
down), the report to hirdir takes its status from ICMP, and the gaps report
explains its missing interface samples by its state (MVP-ACC-10).

Dependencies:
    pytest; tests.unit.query.query_testkit, test_query_status, tests.unit.inventory.

Example:
    $ uv run pytest tests/unit/query/test_query_ping.py
"""

from tests.unit.inventory.test_source_report import joined, report, said, seen
from tests.unit.query.query_testkit import Fleet
from tests.unit.query.test_query_status import row_of
from vakr.domain.enums import (
    AdminState,
    IcmpState,
    InterfaceLifecycle,
    PollExecution,
    ReachabilityStrategy,
    SnmpState,
    StatusColor,
)
from vakr.domain.inventory import Device
from vakr.domain.quality import Quality
from vakr.ports.telemetry.acceptance import PollMark
from vakr.query.acceptance_causes import CAUSE_TEXT, InterfaceEvidence, interface_cause
from vakr.query.acceptance_evidence import DeviceEvidence
from vakr.query.acceptance_slots import GapCause, Slot, SlotKind
from vakr.query.labels import QUALITY_WORDS


def ping_poll(fleet: Fleet, device: Device, icmp: IcmpState = IcmpState.REACHABLE) -> None:
    """Record a poll of a Ping device 30 s ago, as the collector stores it: ICMP alone, flagged.

    Args:
        fleet: The stores.
        device: The device.
        icmp: What ICMP saw.

    Returns:
        None

    Raises:
        None
    """
    fleet.poll(device, ago=30, icmp=icmp, snmp=None, reachability=ReachabilityStrategy.ICMP_ONLY,
               poll_quality=Quality.PING)  # fmt: skip


def test_meta025_a_ping_device_shows_ping_and_its_icmp_result() -> None:
    """E.44 #5: "Ping: OK" in green, "Ping: Down" in red; SNMP is "not polled", never down.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    up = fleet.device("up", own_admin_state=AdminState.PING)
    down = fleet.device("down", own_admin_state=AdminState.PING, poll_address="192.0.2.2")
    ping_poll(fleet, up)
    ping_poll(fleet, down, IcmpState.UNREACHABLE)

    seen_up, seen_down = row_of(fleet, "up"), row_of(fleet, "down")

    assert (seen_up.status.label, seen_up.status.color) == ("Ping: OK", StatusColor.GREEN)
    assert (seen_down.status.label, seen_down.status.color) == ("Ping: Down", StatusColor.RED)
    assert seen_up.admin_state is AdminState.PING
    assert seen_up.snmp.value is None
    assert seen_up.snmp.reason == "ICMP only: SNMP not polled"
    assert QUALITY_WORDS[Quality.PING] == "Ping state: ICMP only; SNMP not polled"


def test_meta025_the_device_page_marks_its_interfaces_and_its_poll() -> None:
    """E.44 #5: each interface and the SNMP requests say "not polled"; the label says Ping.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    d = fleet.device("sw1", own_admin_state=AdminState.PING)
    port = fleet.interface(d, "Gi0/1")
    fleet.sample(port, ago=600)
    ping_poll(fleet, d)

    view = fleet.queries().device_detail("sw1")

    assert view is not None
    assert [(r.state.value, r.state.reason) for r in view.interfaces] == [
        (None, "Ping: SNMP not polled")
    ]
    assert view.row.status.label == "Ping: OK"
    assert dict(view.facts)["SNMP requests"].reason == "ICMP only: SNMP not polled"


def test_meta025_snmp_of_an_earlier_poll_is_not_a_problem() -> None:
    """E.44 #5: set to Ping after an SNMP timeout, it is judged on ICMP before its next poll.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    d = fleet.device("was-active", own_admin_state=AdminState.PING)
    fleet.poll(d, snmp=SnmpState.TIMEOUT)

    row = row_of(fleet, "was-active")

    assert row.status.label == "Ping: OK"
    assert row.snmp.reason == "ICMP only: SNMP not polled"


def test_meta023_a_ping_device_is_reported_from_icmp() -> None:
    """META-023, E.44 #7: hirdir hears online or unreachable, from ICMP alone.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    for icmp, status in ((IcmpState.REACHABLE, "online"), (IcmpState.UNREACHABLE, "unreachable")):
        fleet = Fleet()
        one = joined(fleet, own_admin_state=AdminState.PING)
        ping_poll(fleet, one, icmp)
        assert said(report(fleet)) == [(status, seen(30))]


def test_mvp_acc_10_ping_explains_missing_interface_samples() -> None:
    """MVP-ACC-10, E.44 #7: a Ping poll's missing interface samples are the device's state.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    iface = InterfaceEvidence("Gi0/1", 0, InterfaceLifecycle.ACTIVE, 0)
    ran = PollMark(60_000_000, 60, PollExecution.COMPLETE, Quality.PING, 60_000_000, 60_500_000)
    plain = ran._replace(quality=Quality.NONE)

    assert interface_cause(Slot(60_000_000, 60, SlotKind.RAN, ran), None, iface) is (
        GapCause.ADMIN_STATE
    )
    assert interface_cause(Slot(60_000_000, 60, SlotKind.RAN, plain), None, iface) is (
        GapCause.UNEXPLAINED
    )
    assert "Ping" in CAUSE_TEXT[GapCause.ADMIN_STATE]


def test_mvp_acc_10_only_a_stopped_device_expects_no_poll() -> None:
    """MVP-ACC-10, E.44 #7: Disabled and Retired explain a slot with no poll; Ping is still polled.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    for state in AdminState:
        evidence = DeviceEvidence(0, state, 10, ())
        stopped = state in (AdminState.DISABLED, AdminState.RETIRED)
        assert evidence.offline_since(20) is stopped
        assert not evidence.offline_since(5)
