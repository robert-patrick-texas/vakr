# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""The ``snmp`` profile: bounded walks of the MIBs vakr discovers (FIELD-002).

Discovery and simulator fixtures need real agent behaviour: what the
system group says, how IF-MIB and ifXTable look on each platform, which
IP-MIB table (``ipAddressTable`` or the deprecated ``ipAddrTable``) the
agent fills, and what ENTITY-MIB and CISCO-STACKWISE-MIB say of a chassis
or a switch stack (ADR-038). For each listed device this profile runs one
``snmpbulkwalk -On -Ot -Oe -Cr10`` per subtree, then samples
``sysUpTime`` a second time at least ``--uptime-gap`` seconds after the
first, so development can check the agent's tick rate (uptime
classification, section 8.8).

A device's answer larger than the path's MTU travels in fragments, and a
firewall or an IPsec tunnel may drop them. A walk that then times out, on a
device that did answer, is done once more with 3 rows a request: 3 of the
longest texts (255 octets) fit in one packet of 1400 bytes (E.74).

Dependencies:
    fieldkit_snmpconf: Private net-snmp configuration holding the credentials:
        a community, or an SNMPv3 user (E.51), and the version and port.
    fieldkit_context: Run context, step log, and bundle.
    fieldkit_walk: One walk, bounded in records and in time.

Safety:
    Devices are walked one at a time with at most one request in flight,
    with ``--device-pause`` between devices, to protect weak control
    planes. Each walk stops at ``--max-walk-records`` records or
    ``--walk-timeout`` seconds: the kit stops the walk program, so the
    device gets no more requests. No walk starts once ``--time-budget`` is
    used up. Only GET and GETBULK requests are sent.
    The community and SNMPv3's passphrases reach net-snmp only through the
    private ``snmp.conf``; none is ever an argument.

Example:
    >>> parse_ticks(".1.3.6.1.2.1.1.3.0 = 214")
    214
"""

import os
import re
import time
from typing import Any

from fieldkit_context import Context
from fieldkit_run import CommandResult, run_command
from fieldkit_snmpconf import private_snmp_env
from fieldkit_walk import bounded_walk

WALKS = (
    ("system", "1.3.6.1.2.1.1"),
    ("ifTable", "1.3.6.1.2.1.2.2"),
    ("ifXTable", "1.3.6.1.2.1.31.1.1"),
    ("ipAddressTable", "1.3.6.1.2.1.4.34"),
    ("ipAddrTable", "1.3.6.1.2.1.4.20"),
    # A chassis, and a switch stack's members (ADR-038): RFC 6933 and CISCO-STACKWISE-MIB.
    ("entPhysicalTable", "1.3.6.1.2.1.47.1.1.1"),
    ("cswStackInfo", "1.3.6.1.4.1.9.9.500.1.2"),
)
SYS_UPTIME = "1.3.6.1.2.1.1.3.0"
REPETITIONS = (10, 3)  # E.74: rows a request, and rows of the second walk after a timeout
_TICKS_RE = re.compile(r"= (?:Timeticks: )?\(?(\d+)\)?")


def parse_ticks(text: str) -> int | None:
    """Extract the ``sysUpTime`` value from ``snmpget -On -Ot`` output.

    Args:
        text: Command output.

    Returns:
        int | None: Hundredths of a second, or ``None`` if absent.

    Raises:
        None
    """
    match = _TICKS_RE.search(text)
    return int(match[1]) if match else None


def _snmp_options(ctx: Context) -> list[str]:
    """Return the shared net-snmp options; never a credential.

    The version comes from the private ``snmp.conf`` (``defVersion``), so the
    same options serve SNMPv2c and SNMPv3.

    Args:
        ctx: Run context.

    Returns:
        list[str]: Output format, timeout, and retries.

    Raises:
        None
    """
    args = ctx.args
    return ["-On", "-Ot", "-Oe", "-t", str(args.snmp_timeout), "-r", str(args.snmp_retries)]


def _uptime(ctx: Context, device: str, env: dict[str, str]) -> dict[str, Any]:
    """Sample ``sysUpTime`` once.

    Args:
        ctx: Run context.
        device: Agent address.
        env: Environment with the private net-snmp configuration.

    Returns:
        dict[str, Any]: ``ticks`` (or ``None``), local ``monotonic`` time,
        and ``error`` if the request failed.

    Raises:
        None
    """
    argv = ["snmpget", *_snmp_options(ctx), device, SYS_UPTIME]
    result = run_command(argv, ctx.args.walk_timeout, env=env)
    sample: dict[str, Any] = {"ticks": parse_ticks(result.stdout), "monotonic": time.monotonic()}
    if not result.ok:
        sample["error"] = result.error or result.stderr.strip()[:200]
    return sample


def _bulk(
    ctx: Context, device: str, oid: str, env: dict[str, str], rows: int
) -> CommandResult:  # fmt: skip
    """Walk one subtree once.

    Args:
        ctx: Run context.
        device: Agent address.
        oid: The subtree.
        env: Environment with the private net-snmp configuration.
        rows: Rows to ask for in each request.

    Returns:
        CommandResult: The walk's output.

    Raises:
        None
    """
    argv = ["snmpbulkwalk", *_snmp_options(ctx), f"-Cr{rows}", device, oid]
    return bounded_walk(argv, ctx.args.walk_timeout, ctx.args.max_walk_records, env)


def _walk(
    ctx: Context, device: str, label: str, walk: tuple[str, str], env: dict[str, str],
    answers: bool = True,
) -> None:  # fmt: skip
    """Run one bounded subtree walk as one step and store its output.

    Args:
        ctx: Run context.
        device: Agent address.
        label: Path label for the device.
        walk: ``(name, oid)`` of the subtree.
        env: Environment with the private net-snmp configuration.
        answers: Whether the device answered before, so that a timeout may
            mean an answer too large for the path.

    Returns:
        None

    Raises:
        None
    """
    name, oid = walk
    member = f"snmp/{label}/{name}.txt"
    with ctx.steps.step(f"snmp.{label}.{name}") as record:
        result = _bulk(ctx, device, oid, env, REPETITIONS[0])
        lost = answers and not result.ok and "Timeout" in result.stderr
        if lost and not ctx.steps.expired():
            again = _bulk(ctx, device, oid, env, REPETITIONS[1])
            result = max(result, again, key=lambda r: len(r.stdout))
            record["walked_again"] = f"{REPETITIONS[1]} rows a request, after a timeout"
        record["returncode"] = result.returncode
        record["records"] = sum(1 for line in result.stdout.splitlines() if line.startswith("."))
        if result.truncated and not result.error:
            # A limit, not a failure: the records before it are good fixtures.
            record["note"] = f"stopped at {record['records']} records"
            ctx.bundle.notes.append(f"{member}: stopped at {record['records']} records")
        elif not result.ok:
            record["error"] = result.error or result.stderr.strip()[:200] or "no output"
        if result.stdout:
            ctx.bundle.add_text(member, result.stdout, kind="snmpwalk")


def _device(ctx: Context, device: str, env: dict[str, str]) -> None:
    """Walk every subtree of one device and bracket it with uptime samples.

    Args:
        ctx: Run context.
        device: Agent address.
        env: Environment with the private net-snmp configuration.

    Returns:
        None

    Raises:
        None
    """
    label = ctx.label(device)
    first = _uptime(ctx, device, env)
    extra = tuple((f"extra-{oid}", oid) for oid in ctx.args.extra_oid)
    walks = WALKS + extra
    for index, walk in enumerate(walks):
        if ctx.steps.expired():  # one walk may take minutes, so look before each
            left = ", ".join(name for name, _ in walks[index:])
            ctx.bundle.notes.append(f"snmp/{label}: time budget reached, not walked: {left}")
            break
        _walk(ctx, device, label, walk, env, answers=first["ticks"] is not None)
    # Space the two samples so the tick rate is measurable (~100 ticks/s).
    time.sleep(max(0.0, ctx.args.uptime_gap - (time.monotonic() - first["monotonic"])))
    second = _uptime(ctx, device, env)
    elapsed = second["monotonic"] - first["monotonic"]
    rate = None
    if first["ticks"] is not None and second["ticks"] is not None and elapsed > 0:
        rate = round((second["ticks"] - first["ticks"]) / elapsed, 2)
    samples = {"first": first, "second": second, "elapsed_seconds": round(elapsed, 3)}
    ctx.bundle.add_json(f"snmp/{label}/uptime.json", {**samples, "ticks_per_second": rate})


def collect_snmp(ctx: Context) -> None:
    """Run the ``snmp`` profile for every device in ``--devices``.

    Args:
        ctx: Run context; ``ctx.devices`` and ``ctx.snmp`` were loaded
            during preflight.

    Returns:
        None

    Raises:
        ValueError: If no devices were given.
    """
    if not ctx.devices or ctx.snmp is None:
        raise ValueError("the snmp profile needs --devices FILE")
    with private_snmp_env(ctx.snmp, os.environ) as env:
        for index, device in enumerate(ctx.devices):
            if ctx.steps.expired():
                skipped = len(ctx.devices) - index
                ctx.bundle.notes.append(f"snmp: time budget reached, {skipped} devices not walked")
                break
            if index:
                time.sleep(ctx.args.device_pause)  # protect device control planes
            _device(ctx, device, env)
