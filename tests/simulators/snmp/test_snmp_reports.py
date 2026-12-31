"""Blueprint 18.3: the ``vakr snmp`` reports explain missing data in operator language.

Reports never show a missing value as ``0``; they say which table stopped
early and why, which interfaces lack fields, why a rate is unavailable
(for example an agent restart between samples), and when Stage 2 never ran.
An agent that answers with nothing usable exits 4 with advice about SNMP
views, rather than looking like success.

Dependencies:
    pytest: Output capture.
    vakr.cli: The report builders and the CLI.

Example:
    $ uv run pytest tests/simulators/snmp/test_snmp_reports.py
"""

import re
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from tests.simulators.snmp.iosxe_dataset import IP_ADDRESS_ENTRY, device_records, router
from tests.simulators.snmp.simkit import fake_community
from tests.simulators.snmp.simlab import threaded_agent
from tests.simulators.snmp.snmprec import Record
from tests.simulators.snmp.test_snmp_no_counters import BARE, COUNTER_COLUMNS
from tests.unit.credentials.credentials_testkit import Install, v2c_table
from vakr.cli.main import main
from vakr.cli.snmp_poll_report import poll_incomplete, poll_report, rate_text
from vakr.cli.snmp_report import discovery_report, effort_text, speed_text, uptime_text
from vakr.collectors.snmp import CapabilityChange, InterfaceSample, SnmpPollResult
from vakr.collectors.snmp.stage1 import InterfaceStatus, Stage1Result
from vakr.collectors.snmp.stage2 import Stage2Result
from vakr.discovery.mib import IF_COLUMNS, IFX_COLUMNS
from vakr.discovery.model import (
    DiscoveredInterface,
    DiscoveryResult,
    SubtableResult,
    SubtableStatus,
    SystemFacts,
)
from vakr.domain.enums import CounterFamily, IfAdminStatus, IfOperStatus, SnmpVersion
from vakr.domain.quality import Quality
from vakr.ports.snmp import SnmpError, SnmpErrorKind, SnmpStats

AT = datetime(2026, 10, 20, tzinfo=UTC)
UP = (IfAdminStatus.UP, IfOperStatus.UP)


def discovery(complete: bool) -> DiscoveryResult:
    """Build a discovery result, complete or with gaps.

    Args:
        complete: Whether every table answered.

    Returns:
        DiscoveryResult: The result.

    Raises:
        None
    """
    timeout = SnmpError(SnmpErrorKind.TIMEOUT, "no answer from x within 2 s")
    tables = (
        SubtableResult("system", SubtableStatus.COMPLETE, 6),
        SubtableResult("ifXTable", SubtableStatus.COMPLETE if complete else SubtableStatus.PARTIAL,
                       9, () if complete else ("ifAlias",), None if complete else timeout),
        SubtableResult("ipAddressTable",
                       SubtableStatus.COMPLETE if complete else SubtableStatus.FAILED),
    )  # fmt: skip
    iface = DiscoveredInterface(
        1, if_name="Gi0/0/0", if_type=6, if_high_speed=1000, admin_status=UP[0], oper_status=UP[1],
        hc_octets=True, missing=() if complete else ("ifAlias",),
    )  # fmt: skip
    quality = Quality.NONE if complete else Quality.PARTIAL_RESPONSE | Quality.MISSING_FIELDS
    system = SystemFacts(sys_name="rtr", sys_uptime_ticks=8_640_000)
    return DiscoveryResult("x:161", AT, AT, 0.1, system, (iface,), tables, SnmpStats(1, 1), quality)


def poll(ticks: int, octets: int, at: float, changes: tuple = ()) -> SnmpPollResult:
    """Build a poll of interface 1.

    Args:
        ticks: ``sysUpTime``.
        octets: Inbound and outbound octets.
        at: Monotonic time.
        changes: Learned capabilities.

    Returns:
        SnmpPollResult: The poll.

    Raises:
        None
    """
    stamp = AT + timedelta(seconds=at)
    stage1 = Stage1Result(stamp, at, ticks, (InterfaceStatus(1, *UP),), SnmpStats(1, 1))
    sample = InterfaceSample(
        1, None, stamp, at, CounterFamily.HC64, *UP, octets, octets, 10, 10, 0, 0
    )
    stage2 = Stage2Result((sample,), changes, SnmpStats(1, 1))
    return SnmpPollResult("x:161", SnmpVersion.V2C, stamp, at, 0.1, stage1, stage2, SnmpStats(2, 2))


def test_discovery_report_explains_gaps() -> None:
    """18.3: partial tables, missing fields, and incomplete addresses are spelled out.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    text = "\n".join(discovery_report(discovery(complete=False), "net", SnmpVersion.V2C))
    assert "stopped early: no answer from x within 2 s" in text
    assert "Some data did not arrive. Values shown as ? are missing, not zero." in text
    assert "Interface addresses are incomplete" in text
    assert "Interfaces with missing fields: 1 (ifAlias)" in text
    assert "sysDescr     ?" in text
    assert "1 d 00:00:00" in text
    assert "1 interface discovered, 1 admin up and oper up:" in text  # E.73 #3
    assert "1 request, 1 answered, 0 timed out, 0 retries" in text
    clean = "\n".join(discovery_report(discovery(complete=True), "net", SnmpVersion.V2C))
    assert "did not arrive" not in clean


def test_a_smaller_request_is_put_down_to_its_real_causes() -> None:
    """18.3, E.75: a lost answer reduces a request too, so "after tooBig" was not always true.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    text = effort_text(SnmpStats(5, 3, 2, 1, 1, 0.5))
    assert text.endswith("request size reduced 1 time, after an answer was too large or lost")
    assert "reduced" not in effort_text(SnmpStats(5, 5))


@pytest.mark.parametrize(("fault", "code"), [("prefix", 0), ("contact", 0), ("path", 1)])
def test_disc_008_discover_exits_1_only_when_a_table_was_cut_short(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
    fault: str, code: int,
) -> None:  # fmt: skip
    """DISC-008, E.75: an address without a known prefix is normal, and ended with 1 before.

    Args:
        tmp_path: The relocated install.
        monkeypatch: Sets ``VAKR_ROOT``.
        capsys: Output capture.
        fault: ``prefix``: an address has no known prefix; ``contact``: the agent has no
            ``sysContact``; ``path``: the path loses the answers of the port descriptions.
        code: The exit status expected.

    Returns:
        None

    Raises:
        None
    """
    records = {r.oid: r for r in device_records(router(1))}
    if fault == "contact":
        del records[1, 3, 6, 1, 2, 1, 1, 4, 0]
    for oid in list(records):
        if fault == "prefix" and oid[: len(IP_ADDRESS_ENTRY) + 1] == (*IP_ADDRESS_ENTRY, 5):
            records[oid] = Record(oid, "6", "0.0")  # zeroDotZero: the agent knows no prefix
        if fault == "path" and oid[:-1] == IFX_COLUMNS["ifAlias"]:
            records[oid] = Record(oid, "4", "x" * 255)
    community = fake_community()
    monkeypatch.setenv("VAKR_ROOT", str(tmp_path))
    Install.under(tmp_path).write(v2c_table("one", community))
    with threaded_agent({community: list(records.values())}, 700) as port:
        status = main(["snmp", "discover", "127.0.0.1", "--port", str(port), "--credential", "one",
                       "--timeout", "1", "--retries", "0", "--dev"])  # fmt: skip
    out = capsys.readouterr().out
    assert status == code, out
    assert ("Some data did not arrive" in out) is (code == 1)
    assert ("Interfaces with missing fields" in out) is (fault != "contact")
    if fault == "prefix":  # shown as a host address, as snmp.md says, and the port is named
        assert re.search(r"198\.51\.100\.101/32\b", out)
        assert re.search(r"missing fields: .*\b2 \(address_prefix\)", out)


@pytest.mark.parametrize(
    ("fault", "code", "note"),
    [("none", 0, ""), ("bare", 0, "A counter that the device does not have"),
     ("packets", 0, "A counter that the device does not have"),
     ("lost", 1, "Some values did not arrive"), ("view", 1, "No interface gave a counter")],
)  # fmt: skip
@pytest.mark.parametrize("extra", [(), ("--rate-after", "1")])
def test_disc_008_poll_exits_0_when_a_port_has_no_counters(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
    fault: str, code: int, note: str, extra: tuple[str, ...],
) -> None:  # fmt: skip
    """DISC-008, SNMP-010, E.75: what a device does not have is normal; a lost answer is not.

    Args:
        tmp_path: The relocated install.
        monkeypatch: Sets ``VAKR_ROOT``.
        capsys: Output capture.
        fault: ``bare``: two ports have no counter; ``packets``: one port counts octets and
            no packets, as a Catalyst 9300's do too; ``lost``: the answers with one port's
            errors are lost; ``view``: no port gives a counter.
        code: The exit status expected.
        note: The line that says what a ``?`` stands for; empty for none.
        extra: Options for a second poll.

    Returns:
        None

    Raises:
        None
    """
    columns, bare = IF_COLUMNS | IFX_COLUMNS, set(COUNTER_COLUMNS)
    counted = {columns[n] for n in columns if "Pkts" in n}
    gone = {
        "bare": lambda oid: oid[:-1] in bare and oid[-1] in BARE,
        "packets": lambda oid: oid[:-1] in counted and oid[-1] == BARE[0],
        "view": lambda oid: oid[:-1] in bare,
    }.get(fault, lambda _: False)
    records = [r for r in device_records(router(1)) if not gone(r.oid)]
    community = fake_community()
    monkeypatch.setenv("VAKR_ROOT", str(tmp_path))
    Install.under(tmp_path).write(v2c_table("one", community))
    lost = ((*IF_COLUMNS["ifInErrors"], BARE[0]),) if fault == "lost" else ()
    with threaded_agent({community: records}, lost=lost) as port:
        status = main(["snmp", "poll", "127.0.0.1", "--port", str(port), "--credential", "one",
                       "--timeout", "1", "--retries", "0", "--dev", *extra])  # fmt: skip
    out = capsys.readouterr().out
    assert status == code, out
    notes = [line for line in out.splitlines() if "shown as ?" in line or "SNMP view" in line]
    assert [line.startswith(note) for line in notes] == ([True] if note else [])


def test_disc_008_a_poll_without_an_uptime_or_a_state_is_incomplete() -> None:
    """DISC-008, E.75: Stage 1 asks only for what every device has.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    whole = poll(1_000_000, 900_000, 0.0)
    assert not poll_incomplete(whole)
    stage1 = replace(whole.stage1, quality=Quality.MISSING_FIELDS)
    assert poll_incomplete(replace(whole, stage1=stage1, quality=Quality.MISSING_FIELDS))


@pytest.mark.parametrize(
    ("speed", "high", "text"),
    [(None, 10_000, "10 Gb/s"), (None, 1_500, "1500 Mb/s"), (64_000, 0, "64 kb/s"),
     (2_000_000, None, "2 Mb/s"), (4_294_967_295, 0, "?"), (None, None, "?")],
)  # fmt: skip
def test_speed_and_rate_text(speed: int | None, high: int | None, text: str) -> None:
    """RATE-008: speeds prefer ifHighSpeed; saturated or missing speeds are unknown.

    Args:
        speed: ``ifSpeed``.
        high: ``ifHighSpeed``.
        text: Expected rendering.

    Returns:
        None

    Raises:
        None
    """
    assert speed_text(speed, high) == text
    assert uptime_text(None) == "?"
    assert [rate_text(v) for v in (None, 2.5e9, 512.0)] == ["?", "2.5 Gb/s", "512 b/s"]


def test_poll_report_explains_unavailable_rates_and_learning() -> None:
    """18.3, RATE-004: an agent restart between samples withholds rates and says why.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    learned = (CapabilityChange(1, "discontinuity", False),)
    first, rebooted = poll(1_000_000, 900_000, 0.0), poll(100, 10, 60.0, learned)
    text = "\n".join(poll_report(discovery(True), [first, rebooted], "net"))
    assert "unavailable: the SNMP agent restarted between the samples" in text
    assert (
        "Learned unsupported counters (not requested again until re-probe): 1 discontinuity" in text
    )
    single = "\n".join(poll_report(discovery(True), [first], "net"))
    assert "add --rate-after SECONDS" in single
    assert re.search(r"IN-ERR +OUT-ERR +IN-DROP +OUT-DROP", single)  # E.57 #16
    assert single.count("?") == 2  # no count of drops arrived: never 0
    no_stage2 = SnmpPollResult("x:161", SnmpVersion.V2C, AT, 0.0, 2.0, first.stage1, None)
    assert "Stage 2 was not run" in poll_report(discovery(True), [no_stage2], "net")[-1]


def test_agent_with_nothing_usable_exits_4(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """E.2 row 7: an agent that answers with nothing usable is "SNMP failing", not success.

    Args:
        tmp_path: The relocated install.
        monkeypatch: Sets ``VAKR_ROOT``.
        capsys: Output capture.

    Returns:
        None

    Raises:
        None
    """
    community = fake_community()
    monkeypatch.setenv("VAKR_ROOT", str(tmp_path))
    Install.under(tmp_path).write(v2c_table("empty", community))
    with threaded_agent({community: []}) as port:  # a view that holds nothing
        argv = ["snmp", "poll", "127.0.0.1", "--port", str(port), "--credential", "empty", "--dev"]
        code = main(argv)
    out = capsys.readouterr().out
    assert code == 4
    assert "answered, but with nothing usable" in out
    assert "SNMP view" in out
