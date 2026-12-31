# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Tests of the walks of ENTITY-MIB and CISCO-STACKWISE-MIB (FIELD-002, FIELD-005, FIELD-009).

The field kit walks a chassis's and a switch stack's tables so that a real
stack becomes simulator data (ADR-038, blueprint E.46 #54 to #57). Fake
``snmpbulkwalk`` and ``snmpget`` commands first on ``PATH`` log what they
were started with and answer with a made-up stack. The tests prove that the
kit only reads, that each walk stops at its record limit and its time limit,
and that serial numbers, MAC addresses, and what a person typed are
pseudonymized while the rest stays a valid fixture.

Dependencies:
    pytest: Test runner and ``monkeypatch``.
    fieldkit: The command-line entry point under test.
    fieldkit_mibscrub, fieldkit_scrub, fieldkit_pseudo: The walk scrub.
    fieldkit_testkit: ``fake_command`` and ``read_bundle``.

Safety:
    The community, serial numbers, and MAC addresses are made up; the MACs
    are in the documentation range 00:00:5e:00:53:00/24. No network traffic.

Example:
    $ uv run pytest tools/fieldkit/test_fieldkit_hardware.py
"""

import json
import os
from pathlib import Path

import fieldkit
import fieldkit_run
import pytest
from fieldkit_mibscrub import scrub_walk
from fieldkit_pseudo import Pseudonymizer
from fieldkit_scrub import Scrubber
from fieldkit_testkit import fake_command, read_bundle

ENTITY = "1.3.6.1.2.1.47.1.1.1"
STACKWISE = "1.3.6.1.4.1.9.9.500.1.2"
DEVICE = "192.0.2.10"
ENTITY_WALK = """\
.1.3.6.1.2.1.47.1.1.1.1.2.1 = STRING: "c93xx Stack"
.1.3.6.1.2.1.47.1.1.1.1.2.1000 = STRING: "C9300-48P"
.1.3.6.1.2.1.47.1.1.1.1.5.1 = INTEGER: 11
.1.3.6.1.2.1.47.1.1.1.1.5.1000 = INTEGER: 3
.1.3.6.1.2.1.47.1.1.1.1.5.2000 = INTEGER: 3
.1.3.6.1.2.1.47.1.1.1.1.7.1000 = STRING: "Switch 1"
.1.3.6.1.2.1.47.1.1.1.1.11.1 = STRING: ""
.1.3.6.1.2.1.47.1.1.1.1.11.1000 = STRING: "FOC0000A101"
.1.3.6.1.2.1.47.1.1.1.1.11.2000 = STRING: "QZX-7781-B"
.1.3.6.1.2.1.47.1.1.1.1.13.1000 = STRING: "C9300-48P"
.1.3.6.1.2.1.47.1.1.1.1.14.1000 = STRING: "closet core-1.example.net"
.1.3.6.1.2.1.47.1.1.1.1.15.1000 = STRING: "ASSET 4471"
.1.3.6.1.2.1.47.1.1.1.1.17.1000 = Hex-STRING: 07 E3 05 0F 00 00 00 00
"""
STACKWISE_WALK = """\
.1.3.6.1.4.1.9.9.500.1.2.1.1.1.1000 = Gauge32: 1
.1.3.6.1.4.1.9.9.500.1.2.1.1.3.1000 = INTEGER: 1
.1.3.6.1.4.1.9.9.500.1.2.1.1.7.1000 = Hex-STRING: 00 00 5E 00 53 01
.1.3.6.1.4.1.9.9.500.1.2.1.1.7.2000 = STRING: 0:0:5e:0:53:2
.1.3.6.1.4.1.9.9.500.1.2.1.1.7.3000 = Hex-STRING: 00 00 00 00 00 00
.1.3.6.1.4.1.9.9.500.1.2.2.1.1.63 = INTEGER: 1
"""
IDENTITIES = ("FOC0000A101", "QZX", "7781", "core-1", "example.net", "4471", "00 00 5E 00 53 01",
              "0:0:5e:0:53:2")  # fmt: skip
FAKE_SNMP = r"""
import time
with open(os.environ["FAKE_SNMP_LOG"], "a") as log:
    log.write(json.dumps(sys.argv) + "\n")
oid, mode = sys.argv[-1], os.environ["FAKE_ENTITY"]
if oid == "1.3.6.1.2.1.47.1.1.1" and mode == "endless":
    index = 0
    while True:
        index += 1
        print(f'.1.3.6.1.2.1.47.1.1.1.1.2.{index} = STRING: "Port {index}"', flush=True)
walks = json.loads(os.environ["FAKE_WALKS"])
if oid == "1.3.6.1.2.1.47.1.1.1" and mode == "slow":
    print("\n".join(walks[oid].splitlines()[:3]), flush=True)
    time.sleep(30)
missing = "." + oid + " = No Such Object available on this agent at this OID\n"
sys.stdout.write(walks.get(oid, missing))
"""


@pytest.fixture
def stack_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """Install fake SNMP commands that answer with a stack, and write the input files.

    Args:
        tmp_path: Per-test directory.
        monkeypatch: Sets ``PATH``, ``HOME``, and the fake's settings.

    Returns:
        dict[str, Path]: ``log``, ``community``, ``devices``, and ``out`` paths.

    Raises:
        None
    """
    for name in ("snmpbulkwalk", "snmpget"):
        fake_command(tmp_path / "bin", name, FAKE_SNMP)
    paths = {name: tmp_path / name for name in ("log", "community", "devices", "out")}
    paths["community"].write_text("fk-test-community-47\n", encoding="ascii")
    paths["community"].chmod(0o600)
    paths["devices"].write_text(f"{DEVICE}\n", encoding="ascii")
    paths["out"].mkdir()
    uptime = ".1.3.6.1.2.1.1.3.0 = 5\n"
    walks = {ENTITY: ENTITY_WALK, STACKWISE: STACKWISE_WALK, "1.3.6.1.2.1.1.3.0": uptime}
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_SNMP_LOG", str(paths["log"]))
    monkeypatch.setenv("FAKE_WALKS", json.dumps(walks))
    monkeypatch.setenv("FAKE_ENTITY", "stack")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    return paths


def collect(paths: dict[str, Path], *extra: str) -> dict[str, bytes]:
    """Run ``collect --profile snmp`` against the fakes, and read the bundle.

    Args:
        paths: Paths from the ``stack_env`` fixture.
        *extra: More options.

    Returns:
        dict[str, bytes]: Member name to content.

    Raises:
        AssertionError: If the run fails.
    """
    argv = ["collect", "--profile", "snmp", "--devices", str(paths["devices"]),
            "--community-file", str(paths["community"]), "--no-encrypt",
            "--output-dir", str(paths["out"]), "--uptime-gap", "0", "--device-pause", "0",
            *extra]  # fmt: skip
    assert fieldkit.main(argv) == 0
    (bundle,) = paths["out"].glob("*.tar.gz")
    return read_bundle(bundle)


def test_field002_walks_entity_mib_and_stackwise_and_only_reads(stack_env: dict[str, Path]) -> None:
    """The snmp profile walks both subtrees with GETBULK alone, each into its own member.

    Args:
        stack_env: Fake SNMP environment.

    Returns:
        None

    Raises:
        None
    """
    content = collect(stack_env)
    assert content[f"snmp/{DEVICE}/entPhysicalTable.txt"].decode() == ENTITY_WALK
    assert content[f"snmp/{DEVICE}/cswStackInfo.txt"].decode() == STACKWISE_WALK
    calls = [json.loads(line) for line in stack_env["log"].read_text().splitlines()]
    # Read-only: every request is a GET or a GETBULK; nothing could set a value.
    assert {Path(argv[0]).name for argv in calls} == {"snmpbulkwalk", "snmpget"}
    walked = [argv[-1] for argv in calls if Path(argv[0]).name == "snmpbulkwalk"]
    assert walked[-2:] == [ENTITY, STACKWISE]
    assert all("-Cr10" in argv for argv in calls if Path(argv[0]).name == "snmpbulkwalk")
    manifest = json.loads(content["manifest.json"])
    assert manifest["parameters"]["snmp"]["max_walk_records"] == 100_000
    assert manifest["parameters"]["snmp"]["walk_timeout"] == 180
    assert manifest["errors"] == []


def test_field009_a_walk_stops_at_its_record_limit(
    stack_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A walk that would go on for ever is stopped at --max-walk-records, and says so.

    The fake never ends, so only a stopped program lets the run finish
    before the walk's time limit, which would be an error.

    Args:
        stack_env: Fake SNMP environment.
        monkeypatch: Makes the ENTITY-MIB walk endless.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setenv("FAKE_ENTITY", "endless")
    content = collect(stack_env, "--max-walk-records", "100", "--walk-timeout", "30")
    walk = content[f"snmp/{DEVICE}/entPhysicalTable.txt"].decode().splitlines()
    assert len(walk) == 100
    assert walk[-1] == '.1.3.6.1.2.1.47.1.1.1.1.2.100 = STRING: "Port 100"'
    manifest = json.loads(content["manifest.json"])
    assert manifest["errors"] == []
    assert f"snmp/{DEVICE}/entPhysicalTable.txt: stopped at 100 records" in manifest["notes"]
    assert content[f"snmp/{DEVICE}/cswStackInfo.txt"].decode() == STACKWISE_WALK


def test_field009_a_walk_stops_at_its_time_limit(
    stack_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A walk that hangs is killed at --walk-timeout; what it gave before is kept.

    Args:
        stack_env: Fake SNMP environment.
        monkeypatch: Makes the ENTITY-MIB walk hang after three records.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setenv("FAKE_ENTITY", "slow")
    content = collect(stack_env, "--walk-timeout", "1")
    walk = content[f"snmp/{DEVICE}/entPhysicalTable.txt"].decode()
    assert walk.splitlines() == ENTITY_WALK.splitlines()[:3]
    errors = json.loads(content["manifest.json"])["errors"]
    assert errors == [f"snmp.{DEVICE}.entPhysicalTable: timed out after 1s"]
    assert content[f"snmp/{DEVICE}/cswStackInfo.txt"].decode() == STACKWISE_WALK


def test_field005_stack_identities_are_pseudonymized_and_the_rest_kept() -> None:
    """Serials, MACs, and typed text go; classes, roles, names, and dates stay (E.46 #56).

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    scrubber = Scrubber(Pseudonymizer(bytes(32)))
    entity = scrub_walk(scrubber, ENTITY_WALK)
    stackwise = scrub_walk(scrubber, STACKWISE_WALK)
    for leaked in IDENTITIES:
        assert leaked not in entity + stackwise, leaked
    # Every record keeps its OID and its place, so the walk is still a fixture.
    for before, after in ((ENTITY_WALK, entity), (STACKWISE_WALK, stackwise)):
        assert [line.split(" = ")[0] for line in after.splitlines()] == [
            line.split(" = ")[0] for line in before.splitlines()]  # fmt: skip
    values = dict(line.split(" = ", 1) for line in (entity + stackwise).splitlines())
    ent, csw = ".1.3.6.1.2.1.47.1.1.1.1.", ".1.3.6.1.4.1.9.9.500.1.2."
    assert values[f"{ent}5.1"] == "INTEGER: 11"
    assert values[f"{ent}7.1000"] == 'STRING: "Switch 1"'
    assert values[f"{ent}13.1000"] == 'STRING: "C9300-48P"'
    assert values[f"{ent}11.1"] == 'STRING: ""'  # a blank serial stays blank, never a pseudonym
    assert values[f"{ent}17.1000"] == "Hex-STRING: 07 E3 05 0F 00 00 00 00"
    assert values[f"{csw}1.1.1.1000"] == "Gauge32: 1"
    assert values[f"{csw}1.1.7.3000"] == "Hex-STRING: 00 00 00 00 00 00"
    # One serial has one pseudonym, the one any other text of the run gives it.
    assert values[f"{ent}11.1000"] == f'STRING: "{scrubber.text("FOC0000A101")}"'
    mac = values[f"{csw}1.1.7.1000"].removeprefix("Hex-STRING: ").split()
    assert len(mac) == 6
    assert int(mac[0], 16) & 0x03 == 0x02  # locally administered, unicast


def test_field009_no_walk_starts_after_the_time_budget(
    stack_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A budget used up in the middle of a device ends its walks there, and the notes name the rest.

    Args:
        stack_env: Fake SNMP environment.
        monkeypatch: Uses the budget up once ENTITY-MIB is walked.

    Returns:
        None

    Raises:
        None
    """

    def expired(log: fieldkit_run.StepLog) -> bool:
        """Say that the budget is used up once ENTITY-MIB is walked.

        Args:
            log: The step log.

        Returns:
            bool: Whether the ENTITY-MIB walk is done.

        Raises:
            None
        """
        return any(step["name"].endswith(".entPhysicalTable") for step in log.steps)

    monkeypatch.setattr(fieldkit_run.StepLog, "expired", expired)
    content = collect(stack_env)
    assert content[f"snmp/{DEVICE}/entPhysicalTable.txt"].decode() == ENTITY_WALK
    assert f"snmp/{DEVICE}/cswStackInfo.txt" not in content
    notes = json.loads(content["manifest.json"])["notes"]
    assert f"snmp/{DEVICE}: time budget reached, not walked: cswStackInfo" in notes
