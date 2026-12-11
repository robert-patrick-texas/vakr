# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Tests for testrun's worker count and its bounded wait (QG-013, Appendix E.40).

The worker count follows the idle CPUs, the free memory, and the cap. A busy
small host is checked again every poll period, and the run starts anyway once
the wait reaches its bound. A busy host with more CPUs than the small-host
size starts at once. A fake proc tree and a fake sleep make every case exact
and instant.

Dependencies:
    pytest: Test runner; ``tmp_path`` holds the fake proc tree.
    testrun_load: Module under test, on the pytest path (pyproject.toml).

Safety:
    Tests only write beneath ``tmp_path``; nothing sleeps.

Example:
    $ uv run pytest tools/testrun/test_testrun_load.py
"""

import math
from pathlib import Path

import pytest
import testrun_load
from testrun_load import (
    GIB,
    Host,
    Limits,
    cgroup_limits,
    measure,
    wait_for_workers,
    workers_for,
)

LIMITS = Limits(min_workers=2, max_workers=8, memory_per_worker=GIB, poll=15, max_wait=60)


def test_qg013_workers_follow_the_scarcest_of_cpus_memory_and_the_cap() -> None:
    """QG-013: idle CPUs, free memory, and the cap each limit the count.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert workers_for(Host(32, 30.7, 100 * GIB), LIMITS) == 8
    assert workers_for(Host(32, 5.4, 100 * GIB), LIMITS) == 5
    assert workers_for(Host(4, 3.8, 100 * GIB), LIMITS) == 4
    assert workers_for(Host(32, 30.0, int(3.5 * GIB)), LIMITS) == 3
    assert workers_for(Host(4, 0.0, 0), LIMITS) == 0


def test_qg013_a_free_host_starts_at_once() -> None:
    """QG-013: enough free workers start the run without a wait.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    slept: list[float] = []
    lines: list[str] = []
    probe = lambda: Host(4, 3.2, 16 * GIB)  # noqa: E731 - a one-line fake
    assert wait_for_workers(LIMITS, lines.append, probe, slept.append) == 3
    assert slept == []
    assert lines == ["3 workers (3.2 of 4 CPUs idle, 16 GiB memory free)"]


def test_qg013_a_busy_host_is_checked_each_poll_until_it_frees() -> None:
    """QG-013: the run waits one poll period per busy check, then starts.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    hosts = iter([Host(8, 0.4, 16 * GIB), Host(8, 1.2, 16 * GIB), Host(8, 6.0, 16 * GIB)])
    slept: list[float] = []
    lines: list[str] = []
    assert wait_for_workers(LIMITS, lines.append, lambda: next(hosts), slept.append) == 6
    assert slept == [15, 15]
    assert lines[0].startswith("host busy (0.4 of 8 CPUs idle")
    assert lines[-1].startswith("6 workers")


def test_qg013_the_wait_is_bounded_and_the_run_starts_anyway() -> None:
    """QG-013: after ``max_wait`` the run starts with what is free, at least one.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    slept: list[float] = []
    lines: list[str] = []
    limits = Limits(min_workers=2, max_workers=8, poll=25, max_wait=60, sample=1)
    probe = lambda: Host(8, 0.2, 16 * GIB)  # noqa: E731 - a one-line fake
    assert wait_for_workers(limits, lines.append, probe, slept.append) == 1
    assert slept == [25, 25, 6]
    assert sum(slept) + (len(slept) + 1) * limits.sample == limits.max_wait
    assert lines[-1].startswith("host still busy after 60 s; starting anyway with 1 worker (")


@pytest.mark.parametrize(
    ("host", "workers"),
    [
        (Host(9, 0.3, 16 * GIB), 1),
        (Host(64, 1.4, 375 * GIB), 1),
        (Host(64, 60.0, int(1.5 * GIB)), 1),
    ],
)
def test_qg013_a_busy_host_above_the_small_host_size_starts_at_once(
    host: Host, workers: int
) -> None:
    """QG-013: more CPUs than ``small_host_cpus`` (8) never waits (the Architect, 2026-12-11).

    The run starts on the first measurement with what is free, at least one
    worker, through the same path that ends a wait on a small host. A host
    short of memory is busy too, and starts the same way.

    Args:
        host: A busy host with more than 8 CPUs.
        workers: The workers it starts with.

    Returns:
        None

    Raises:
        None
    """
    slept: list[float] = []
    lines: list[str] = []
    assert wait_for_workers(LIMITS, lines.append, lambda: host, slept.append) == workers
    assert slept == []
    assert lines == [
        f"host busy; more than 8 CPUs, so no wait; starting anyway with 1 worker "
        f"({host.describe()})"
    ]


def test_qg013_a_busy_host_at_the_small_host_size_still_waits() -> None:
    """QG-013: a host with exactly ``small_host_cpus`` CPUs keeps the bounded wait.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    slept: list[float] = []
    lines: list[str] = []
    limits = Limits(min_workers=2, max_workers=8, poll=15, max_wait=60, small_host_cpus=4)
    probe = lambda: Host(4, 0.4, 16 * GIB)  # noqa: E731 - a one-line fake
    assert wait_for_workers(limits, lines.append, probe, slept.append) == 1
    assert slept == [15, 15, 15, 10]
    assert lines[0] == "host busy (0.4 of 4 CPUs idle, 16 GiB memory free); checking again in 15 s"
    assert lines[-1].startswith("host still busy after 60 s; starting anyway with 1 worker (")


def _proc(root: Path, idle: int, total_busy: int, available_kib: int) -> None:
    """Write a fake ``/proc/stat`` and ``/proc/meminfo``.

    Args:
        root: The fake proc folder.
        idle: Idle ticks.
        total_busy: User ticks, the only busy field written.
        available_kib: ``MemAvailable`` in KiB.

    Returns:
        None

    Raises:
        None
    """
    root.mkdir(exist_ok=True)
    (root / "stat").write_text(f"cpu  {total_busy} 0 0 {idle} 0 0 0 0 0 0\ncpu0 1 2 3 4\n")
    (root / "meminfo").write_text(f"MemTotal: 99 kB\nMemAvailable: {available_kib} kB\n")


def test_qg013_measure_reads_idle_share_and_available_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """QG-013: idle CPUs are the idle share of the ticks between two readings.

    Args:
        tmp_path: Holds the fake proc tree.
        monkeypatch: Fixes the CPU count and replaces the sleep.

    Returns:
        None

    Raises:
        None
    """
    _proc(tmp_path, idle=1000, total_busy=1000, available_kib=8 * 2**20)
    monkeypatch.setattr(testrun_load.os, "process_cpu_count", lambda: 8)

    def tick(_seconds: float) -> None:
        """Advance the fake counters by 300 idle and 100 busy ticks.

        Args:
            _seconds: Ignored.

        Returns:
            None

        Raises:
            None
        """
        _proc(tmp_path, idle=1300, total_busy=1100, available_kib=8 * 2**20)

    monkeypatch.setattr(testrun_load.time, "sleep", tick)
    assert measure(1.0, tmp_path) == Host(8, 6.0, 8 * GIB)


def test_qg013_an_unexpected_proc_layout_is_an_error(tmp_path: Path) -> None:
    """QG-013: a proc file without the expected line raises ``ValueError``.

    Args:
        tmp_path: Holds the fake proc tree.

    Returns:
        None

    Raises:
        None
    """
    (tmp_path / "stat").write_text("intr 1 2 3\n")
    with pytest.raises(ValueError, match="no cpu summary line"):
        measure(0.0, tmp_path)


def test_qg013_a_one_cpu_host_starts_when_its_cpu_is_idle() -> None:
    """QG-013: a host with fewer CPUs than the minimum is free when all are idle.

    Before this rule, one idle CPU rounded to one worker, below the minimum of
    two, so a 1-CPU host always waited the full 600 s.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    slept: list[float] = []
    lines: list[str] = []
    probe = lambda: Host(1, 0.9, 16 * GIB)  # noqa: E731 - a one-line fake
    assert wait_for_workers(LIMITS, lines.append, probe, slept.append) == 1
    assert slept == []
    assert lines == ["1 worker (0.9 of 1 CPUs idle, 16 GiB memory free)"]


def _cgroup(root: Path, files: dict[str, str]) -> None:
    """Write fake cgroup v2 files below ``root``.

    Args:
        root: The fake cgroup mount.
        files: Path relative to ``root`` to content.

    Returns:
        None

    Raises:
        None
    """
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text + "\n", encoding="ascii")


def test_qg013_a_cgroup_quota_and_memory_limit_narrow_the_host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """QG-013: in a scope with ``CPUQuota=200%`` and 8 GiB, two CPUs and 7 GiB count.

    The tightest value along the cgroup path wins: the scope's CPU quota and
    its parent slice's memory limit minus what the slice already uses.

    Args:
        tmp_path: Holds the fake proc and cgroup trees.
        monkeypatch: Fixes the CPU count and replaces the sleep.

    Returns:
        None

    Raises:
        None
    """
    proc, cgroup = tmp_path / "proc", tmp_path / "cgroup"
    _proc(proc, idle=1000, total_busy=0, available_kib=64 * 2**20)
    (proc / "self").mkdir()
    (proc / "self/cgroup").write_text("0::/user.slice/run.scope\n", encoding="ascii")
    _cgroup(
        cgroup,
        {
            "user.slice/cpu.max": "max 100000",
            "user.slice/memory.max": str(8 * GIB),
            "user.slice/memory.current": str(GIB),
            "user.slice/run.scope/cpu.max": "200000 100000",
            "user.slice/run.scope/memory.max": "max",
        },
    )
    assert cgroup_limits(proc, cgroup) == (2.0, 7 * GIB)
    monkeypatch.setattr(testrun_load.os, "process_cpu_count", lambda: 32)
    monkeypatch.setattr(testrun_load.time, "sleep", lambda _seconds: None)
    host = measure(1.0, proc, cgroup)
    assert (host.cpus, host.free_memory) == (2, 7 * GIB)


def test_qg013_without_cgroup_files_nothing_is_limited(tmp_path: Path) -> None:
    """QG-013: no ``self/cgroup`` or no limit files leave the host view alone.

    Args:
        tmp_path: Holds the fake proc and cgroup trees.

    Returns:
        None

    Raises:
        None
    """
    assert cgroup_limits(tmp_path, tmp_path / "cgroup") == (math.inf, math.inf)
    (tmp_path / "self").mkdir()
    (tmp_path / "self/cgroup").write_text("0::/\n", encoding="ascii")
    assert cgroup_limits(tmp_path, tmp_path / "cgroup") == (math.inf, math.inf)


@pytest.mark.parametrize(("quota", "waits"), [("400000 100000", True), ("max 100000", False)])
def test_qg013_the_cpus_that_count_are_those_left_after_affinity_and_the_quota(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, quota: str, waits: bool
) -> None:
    """QG-013: a busy 4-CPU container on a 64-CPU host is a small host, so it waits.

    The process may run on 64 CPUs (its affinity), and a cgroup CPU quota of
    4 CPUs narrows that to 4, at or under the small-host size of 8. Without
    the quota, the same busy host has 64 CPUs and starts at once.

    Args:
        tmp_path: Holds the fake proc and cgroup trees.
        monkeypatch: Fixes the CPU affinity and makes every CPU busy.
        quota: The container's ``cpu.max``.
        waits: True when the run must wait.

    Returns:
        None

    Raises:
        None
    """
    proc, cgroup = tmp_path / "proc", tmp_path / "cgroup"
    _proc(proc, idle=1000, total_busy=0, available_kib=64 * 2**20)
    (proc / "self").mkdir()
    (proc / "self/cgroup").write_text("0::/box\n", encoding="ascii")
    _cgroup(cgroup, {"box/cpu.max": quota})
    busy = iter(range(100, 10**6, 100))
    monkeypatch.setattr(testrun_load.os, "process_cpu_count", lambda: 64)
    monkeypatch.setattr(
        testrun_load.time, "sleep", lambda _s: _proc(proc, 1000, next(busy), 64 * 2**20)
    )
    slept: list[float] = []
    lines: list[str] = []
    probe = lambda: measure(1.0, proc, cgroup)  # noqa: E731 - a one-line fake
    assert wait_for_workers(LIMITS, lines.append, probe, slept.append) == 1
    assert (slept != []) is waits
    cpus = 4 if waits else 64
    assert f"0.0 of {cpus} CPUs idle" in lines[-1]
