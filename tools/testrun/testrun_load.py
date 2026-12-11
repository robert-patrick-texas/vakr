# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Choose how many test workers the host can take now, waiting a bounded time.

A development host is shared: other projects run their tests on it too. A
test run that starts one worker per CPU on a busy host slows every job on
it, and one that always runs serially wastes an idle host. This module
samples the host's CPU use and free memory, and allows one worker for each
idle CPU (rounded to a whole CPU), as far as the free memory and a cap allow.
A cgroup v2 CPU quota or memory limit, as in a container or a systemd scope,
narrows both. While fewer workers than the minimum are free (or fewer than
the CPUs, on a smaller host), the host is busy. A small host, with at most
``small_host_cpus`` CPUs this process may use, checks again every poll
period. When the wait reaches its bound, it starts anyway with what is free,
at least one. A larger host starts that way at once: it never waits.

Dependencies:
    math, os, pathlib, time: Read ``/proc/stat``, ``/proc/meminfo`` and the
        cgroup v2 files (Linux only); sleep between checks.

Safety:
    Read-only. Every wait is bounded by ``Limits.max_wait``.

Example:
    >>> limits = Limits(min_workers=2, max_workers=8, memory_per_worker=2**30)
    >>> workers_for(Host(cpus=16, free_cpus=5.4, free_memory=64 * 2**30), limits)
    5
"""

import math
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

GIB = 2**30


@dataclass(frozen=True)
class Limits:
    """How the worker count is chosen. Immutable.

    Attributes:
        min_workers: Fewer free workers than this means the host is busy.
        max_workers: The most workers ever started.
        memory_per_worker: Bytes of free memory each worker needs.
        sample: Seconds over which CPU use is measured.
        poll: Seconds between checks while the host is busy.
        max_wait: Seconds to wait for a free host before starting anyway.
        small_host_cpus: Only a host with this many CPUs or fewer waits while busy.
    """

    min_workers: int = 2
    max_workers: int = 8
    memory_per_worker: int = GIB
    sample: float = 1.0
    poll: float = 15.0
    max_wait: float = 600.0
    small_host_cpus: int = 8


@dataclass(frozen=True)
class Host:
    """One measurement of the host. Immutable.

    Attributes:
        cpus: CPUs this process may use.
        free_cpus: CPUs idle during the sample (a share of ``cpus``).
        free_memory: Bytes the kernel reports as available.
    """

    cpus: int
    free_cpus: float
    free_memory: int

    def describe(self) -> str:
        """Say what was measured, for the run's log line.

        Args:
            None

        Returns:
            str: For example ``"29.5 of 32 CPUs idle, 370 GiB memory free"``.

        Raises:
            None
        """
        gib = self.free_memory / GIB
        return f"{self.free_cpus:.1f} of {self.cpus} CPUs idle, {gib:.0f} GiB memory free"


def _cpu_times(stat: Path) -> tuple[int, int]:
    """Read the idle and total CPU time from the first line of ``/proc/stat``.

    Args:
        stat: The ``/proc/stat`` file.

    Returns:
        tuple[int, int]: Idle (idle plus iowait) and total clock ticks.

    Raises:
        OSError: If the file cannot be read.
        ValueError: If its first line is not the ``cpu`` summary.
    """
    fields = stat.read_text(encoding="ascii").split("\n", 1)[0].split()
    if len(fields) < 9 or fields[0] != "cpu":
        raise ValueError(f"{stat}: no cpu summary line")
    # user nice system idle iowait irq softirq steal; guest time is inside user.
    ticks = [int(value) for value in fields[1:9]]
    return ticks[3] + ticks[4], sum(ticks)


def _available_memory(meminfo: Path) -> int:
    """Read ``MemAvailable`` from ``/proc/meminfo``.

    Args:
        meminfo: The ``/proc/meminfo`` file.

    Returns:
        int: Available memory in bytes.

    Raises:
        OSError: If the file cannot be read.
        ValueError: If it has no ``MemAvailable`` line.
    """
    for line in meminfo.read_text(encoding="ascii").splitlines():
        name, _, value = line.partition(":")
        if name == "MemAvailable":
            return int(value.split()[0]) * 1024
    raise ValueError(f"{meminfo}: no MemAvailable line")


def _read(path: Path) -> str:
    """Read a small cgroup file, or return ``""`` when it is absent.

    Args:
        path: The file.

    Returns:
        str: Its stripped content, or ``""``.

    Raises:
        None
    """
    try:
        return path.read_text(encoding="ascii").strip()
    except OSError:
        return ""


def cgroup_limits(proc: Path, root: Path) -> tuple[float, float]:
    """Find the tightest cgroup v2 CPU quota and free memory above this process.

    Args:
        proc: The proc file system, for ``self/cgroup``.
        root: The cgroup v2 mount, normally ``/sys/fs/cgroup``.

    Returns:
        tuple[float, float]: CPUs the quota allows and bytes free under the
        memory limit; ``math.inf`` where nothing limits.

    Raises:
        ValueError: If a cgroup file has an unexpected layout.
    """
    own = next((ln[3:] for ln in _read(proc / "self/cgroup").splitlines() if ln[:3] == "0::"), "")
    cpus = memory = math.inf
    folder = root / own.strip("/") if own else None
    while folder is not None and folder.is_relative_to(root):
        quota, _, period = _read(folder / "cpu.max").partition(" ")
        if quota and quota != "max":
            cpus = min(cpus, int(quota) / int(period))
        limit, current = _read(folder / "memory.max"), _read(folder / "memory.current")
        if limit and limit != "max" and current:
            memory = min(memory, int(limit) - int(current))
        folder = folder.parent if folder != root else None
    return cpus, memory


def measure(
    sample: float, proc: Path = Path("/proc"), cgroup: Path = Path("/sys/fs/cgroup")
) -> Host:
    """Measure the idle CPUs over ``sample`` seconds, and the free memory.

    Args:
        sample: Seconds between the two CPU readings.
        proc: The proc file system; a test passes a fake one.
        cgroup: The cgroup v2 mount; a test passes a fake one.

    Returns:
        Host: The measurement.

    Raises:
        OSError: If a proc file cannot be read.
        ValueError: If a proc or cgroup file has an unexpected layout.
    """
    idle_before, total_before = _cpu_times(proc / "stat")
    time.sleep(sample)
    idle_after, total_after = _cpu_times(proc / "stat")
    elapsed = total_after - total_before
    idle_share = (idle_after - idle_before) / elapsed if elapsed > 0 else 1.0
    quota, cgroup_free = cgroup_limits(proc, cgroup)
    cpus = os.process_cpu_count() or 1
    if quota < cpus:
        cpus = max(1, math.floor(quota))
    memory = min(_available_memory(proc / "meminfo"), cgroup_free)
    return Host(cpus, cpus * idle_share, int(memory))


def workers_for(host: Host, limits: Limits) -> int:
    """Return how many workers fit the idle CPUs and free memory now.

    Args:
        host: The measurement.
        limits: The cap and the memory each worker needs.

    Returns:
        int: Between 0 and ``limits.max_workers``.

    Raises:
        None
    """
    by_memory = host.free_memory // limits.memory_per_worker
    # Rounded, not floored: a quiet 4-CPU runner reads about 3.8 idle CPUs.
    return max(0, min(limits.max_workers, round(host.free_cpus), by_memory))


def _start_anyway(reason: str, workers: int, host: Host, log: Callable[[str], None]) -> int:
    """Start on a busy host with the workers that fit now, at least one.

    Args:
        reason: Why the run starts on a busy host, for the log line.
        workers: The workers that fit now; may be 0.
        host: The measurement, for the log line.
        log: Receives the decision.

    Returns:
        int: ``workers``, at least 1.

    Raises:
        None
    """
    workers = max(workers, 1)
    plural = "s" if workers > 1 else ""
    log(f"{reason}; starting anyway with {workers} worker{plural} ({host.describe()})")
    return workers


def wait_for_workers(
    limits: Limits,
    log: Callable[[str], None],
    probe: Callable[[], Host] | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Choose the workers; on a busy small host, wait at most ``limits.max_wait`` first.

    Args:
        limits: Thresholds, poll period, the bound on the wait, and the small-host size.
        log: Receives one line per busy check and the final decision.
        probe: Measures the host; ``measure`` with ``limits.sample`` if None.
        sleep: Waits between checks; a test passes a fake clock's sleep.

    Returns:
        int: Workers to start, at least 1.

    Raises:
        OSError: If the host cannot be measured.
        ValueError: If a proc file has an unexpected layout.
    """
    probe = probe or (lambda: measure(limits.sample))
    elapsed = 0.0  # every sample and every sleep, so the bound holds exactly
    while True:
        host = probe()
        elapsed += limits.sample
        workers = workers_for(host, limits)
        # A host with fewer CPUs than the minimum is free when all of them are.
        if workers >= min(limits.min_workers, host.cpus):
            log(f"{workers} worker{'s' if workers > 1 else ''} ({host.describe()})")
            return workers
        # The wait keeps a run from overloading a small host and making its tests flaky.
        # A larger host has room for the run beside other work, so it never waits.
        if host.cpus > limits.small_host_cpus:
            reason = f"host busy; more than {limits.small_host_cpus} CPUs, so no wait"
            return _start_anyway(reason, workers, host, log)
        if elapsed + limits.sample >= limits.max_wait:
            return _start_anyway(f"host still busy after {elapsed:.0f} s", workers, host, log)
        step = min(limits.poll, limits.max_wait - elapsed - limits.sample)
        log(f"host busy ({host.describe()}); checking again in {step:.0f} s")
        sleep(step)
        elapsed += step
