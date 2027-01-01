"""Tests of the resilience harness's clock read, ``now_us`` in ``lib.sh`` (MVP-ACC-06, E.36).

The run log the accounting reads holds the times the harness stopped each
collector run (``record_end``), read with ``now_us``. On 2026-12-03 it read
``date +%s%6N``, and uutils date 0.10, Ubuntu 26.04's ``date``, drops the
leading zeros of ``%N`` before it cuts six digits. In the first 0.1 s of a
second it therefore read up to 0.98 s late: S3's restart, made at
1796320400.005 s, was logged at 1796320400.520 s, after a slot at .483 s that
the stopped collector rightly never polled, so the accounting reported that
slot as silent loss (E.36 decision 8). This test runs the real ``now_us``
through a second boundary and fails on that host with the old read.

Dependencies:
    pytest: The test runner.
    bash: The harness's shell (``EPOCHREALTIME`` needs bash 5).

Example:
    $ uv run pytest tests/system/resilience/test_lib.py
"""

import subprocess
import time
from pathlib import Path

LIB = Path(__file__).with_name("lib.sh")
TENTH_US = 100_000
"""The part of each second in which uutils date's ``%6N`` read late."""
ENOUGH = 10
"""Reads in that part that show what ``now_us`` does there."""
SECONDS_TRIED = 5


def test_now_us_reads_the_clock_right_just_after_a_second_turns() -> None:
    """E.36 decision 8: each ``now_us`` lies between two clock reads around it.

    The samples run from just before a second turns to 0.1 s after it, the
    window in which ``date +%s%6N`` read up to 0.98 s late on Ubuntu 26.04.
    Every sample counts, and a second that gave too few is followed by another.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    script = f'source "{LIB}"; while IFS= read -r _; do now_us; done'
    samples: list[tuple[int, int, int]] = []
    with subprocess.Popen(  # noqa: S603 - a fixed command; the path is this checkout's
        ["/bin/bash", "-c", script], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    ) as shell:
        assert shell.stdin is not None
        assert shell.stdout is not None
        shell.stdin.write("\n")  # a slow start must not use up the 0.1 s: wait for an answer
        shell.stdin.flush()
        shell.stdout.readline()
        for _ in range(SECONDS_TRIED):  # on a busy host this process can sleep past the 0.1 s
            turn = int(time.time()) + 1
            time.sleep(max(0.0, turn - 0.02 - time.time()))
            while time.time() < turn + TENTH_US / 1e6:
                before = time.time_ns() // 1000
                shell.stdin.write("\n")
                shell.stdin.flush()
                read = int(shell.stdout.readline())
                samples.append((before, read, time.time_ns() // 1000))
            if sum(read % 1_000_000 < TENTH_US for _, read, _ in samples) >= ENOUGH:
                break
        shell.stdin.close()
    outside = [s for s in samples if not s[0] <= s[1] <= s[2]]
    assert outside == [], f"{len(outside)} of {len(samples)} reads outside the clock: {outside[:3]}"
    assert sum(read % 1_000_000 < TENTH_US for _, read, _ in samples) >= ENOUGH
