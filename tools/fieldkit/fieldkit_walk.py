# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""One SNMP walk, bounded in records and in time (FIELD-002, FIELD-009).

A walk of a large table, such as ENTITY-MIB on a big chassis, can go on for
minutes and fill the bundle. ``bounded_walk`` reads the walk program's
output as it comes and stops the program at the record limit or the time
limit. Stopping the program, not only cutting its output, also stops its
requests to the device's control plane.

Dependencies:
    subprocess, threading, tempfile: Standard library only (FIELD-001).
    fieldkit_run: ``CommandResult`` and the output cap.

Safety:
    The program is started from an argument list, never through a shell,
    with standard input closed. Its standard error goes to a temporary file,
    so a full pipe never blocks it. Nothing here sees the community.

Example:
    >>> bounded_walk(["true"], timeout=5, max_records=10, env={}).truncated
    False
"""

import subprocess
import tempfile
import threading
import time
from collections.abc import Mapping, Sequence
from typing import IO

from fieldkit_run import DEFAULT_OUTPUT_CAP, CommandResult


def _expire(proc: subprocess.Popen[bytes], expired: threading.Event) -> None:
    """Kill a walk at its time limit, unless it has ended.

    Args:
        proc: The walk program.
        expired: Set when the walk is killed here.

    Returns:
        None

    Raises:
        None
    """
    if proc.poll() is None:
        expired.set()
        proc.kill()


def _read_records(stream: IO[bytes] | None, max_records: int) -> tuple[str, bool]:
    """Read walk output up to ``max_records`` records and the output cap.

    A record starts with its numeric OID. A line that goes on with a value,
    such as a Cisco ``sysDescr``, belongs to the record before it.

    Args:
        stream: The walk program's standard output.
        max_records: Records kept; the read stops before the next one.

    Returns:
        tuple[str, bool]: The text kept, and whether a limit stopped the read.

    Raises:
        OSError: If the pipe can't be read.
    """
    kept: list[bytes] = []
    size = records = 0
    stopped = False
    for line in stream or ():
        if line.startswith(b"."):
            if records == max_records:
                stopped = True
                break
            records += 1
        size += len(line)
        if size > DEFAULT_OUTPUT_CAP:
            stopped = True
            break
        kept.append(line)
    return b"".join(kept).decode("utf-8", errors="replace"), stopped


def bounded_walk(
    argv: Sequence[str], timeout: float, max_records: int, env: Mapping[str, str]
) -> CommandResult:
    """Run one walk program, and stop it at ``max_records`` records or ``timeout`` seconds.

    Stopping the program, not only its output, stops its requests to the device.

    Args:
        argv: The walk's argument list; never run through a shell (FIELD-001).
        timeout: Seconds before the program is killed.
        max_records: Records kept.
        env: Environment with the private net-snmp configuration.

    Returns:
        CommandResult: As ``run_command`` gives it. ``truncated`` is true when
        the record limit or the output cap stopped the walk; ``error`` names a
        timeout or a missing program.

    Raises:
        OSError: If the pipe can't be read.
    """
    start = time.monotonic()
    expired = threading.Event()
    with tempfile.TemporaryFile() as errors:
        try:
            # stdin is closed so nothing can prompt; stderr goes to a file so it never blocks.
            proc = subprocess.Popen(  # noqa: S603 - argv is built by the field kit, no shell
                list(argv), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors,
                env=dict(env))  # fmt: skip
        except FileNotFoundError:
            return CommandResult(tuple(argv), None, "", "", 0.0, f"{argv[0]}: not installed")

        timer = threading.Timer(timeout, _expire, (proc, expired))
        timer.daemon = True
        timer.start()
        try:
            out, stopped = _read_records(proc.stdout, max_records)
            if stopped:
                proc.kill()
            proc.wait()
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            if proc.stdout is not None:
                proc.stdout.close()
        errors.seek(0)
        err = errors.read(DEFAULT_OUTPUT_CAP).decode("utf-8", errors="replace")
    seconds = time.monotonic() - start
    if expired.is_set():
        failed = f"timed out after {timeout:g}s"
        return CommandResult(tuple(argv), None, out, err, seconds, failed, stopped)
    code = None if stopped else proc.returncode
    return CommandResult(tuple(argv), code, out, err, seconds, None, stopped)
