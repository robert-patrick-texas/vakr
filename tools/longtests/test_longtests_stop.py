# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Tests of stopping a run: what was made is removed, and nothing is recorded (QG-016, E.93).

The tool runs as a program of its own and gets real signals, so the process groups are
those of a real run.

Dependencies:
    pytest: The ``lab`` fixture comes from ``conftest.py``.

Safety:
    Offline; writes only beneath ``tmp_path``. Signals go to the processes of a test alone.

Example:
    $ uv run pytest tools/longtests/test_longtests_stop.py
"""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import longtests
import pytest
from longtests_record import read

TOOL = Path(longtests.__file__)
SLOW = """command = ["sh", "-c", "(trap 'sleep 0.5; echo removed; exit' TERM; echo up; \
while :; do sleep 0.1; done) & wait", "{package}"]"""
"""The shell ends at once, as make does, and the script under it still cleans up."""


def begin(lab: Any, number: signal.Signals) -> tuple[subprocess.Popen[str], Path]:
    """Start the tool with one slow test, and wait until that test runs.

    Args:
        lab: The repository.
        number: The signal that it will get; it must not start with that one ignored, as it
            would under ``nohup`` or in the background of a script.

    Returns:
        tuple[subprocess.Popen[str], Path]: The tool, and the log of the slow test.

    Raises:
        AssertionError: If the test does not start.
    """
    text = (lab.root / "longtests.toml").read_text(encoding="utf-8")
    line = next(x for x in text.splitlines() if "echo disk;" in x)
    lab.commit({"longtests.toml": text.replace(line, SLOW)})
    lab.ran("pair", lab.git.head())
    signal.signal(number, signal.SIG_DFL)
    config = str(lab.root / "longtests.toml")
    tool = subprocess.Popen(  # noqa: S603 - this tool, no shell
        [sys.executable, str(TOOL), "--config", config, "--root", str(lab.root), "run"],
        stdout=subprocess.PIPE, env=os.environ, text=True,
    )  # fmt: skip
    logs = lab.root / "out/logs"
    end = time.monotonic() + 20
    while not any("up" in p.read_text("utf-8") for p in logs.glob("*-disk.log")):
        assert time.monotonic() < end, "the test did not start"
        time.sleep(0.05)
    return tool, next(logs.glob("*-disk.log"))


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGINT, signal.SIGHUP])
def test_qg016_a_stop_waits_until_the_test_removed_what_it_made(
    lab: Any, number: signal.Signals
) -> None:
    """A stop reaches the test's whole group, its clean-up ends, and nothing is recorded.

    Args:
        lab: The repository.
        number: The signal that the tool gets.

    Returns:
        None

    Raises:
        None
    """
    tool, log = begin(lab, number)
    tool.send_signal(number)
    out, _ = tool.communicate(timeout=20)
    assert tool.returncode == 128 + number
    lines = log.read_text(encoding="utf-8").splitlines()
    assert (lines[0], lines[-1]) == ("up", "removed")  # some shells name the killed sleep between
    assert "stop: disk; they remove what they made" in out
    assert [r.test for r in read(lab.record)[0]] == ["pair"]


def test_qg016_a_terminal_that_is_gone_still_stops_the_tests(lab: Any) -> None:
    """After SIGHUP nobody reads the output: a line that cannot be printed must not end the stop.

    Args:
        lab: The repository.

    Returns:
        None

    Raises:
        None
    """
    tool, log = begin(lab, signal.SIGHUP)
    assert tool.stdout is not None
    tool.stdout.close()
    tool.send_signal(signal.SIGHUP)
    tool.wait(timeout=20)
    assert log.read_text(encoding="utf-8").splitlines()[-1] == "removed"
    assert [r.test for r in read(lab.record)[0]] == ["pair"]
