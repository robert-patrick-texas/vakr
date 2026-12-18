"""The collector's /proc reader for health reports (OBS-001, E.45 #37).

Fake ``/proc`` trees and a fake ``getrusage``: a missing file, a short read,
and a counter that went back each give a missing value, never zero
(invariant 1). The collector's own CPU time and memory come from
``vakr.metrics.process``, as its ``/metrics`` reads them.

Dependencies:
    pytest; vakr.app.collector.resources.

Example:
    $ uv run pytest tests/unit/app/collector/test_col_resources.py
"""

import os
import resource
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest

from vakr.app.collector.resources import Measures, ResourceSampler, parse_boot_id

BOOT = "01929b4a-0000-7000-8000-00000000b007"


def _proc(root: Path, busy: int, idle: int, *, meminfo: str | None = None) -> Path:
    """Write a fake ``/proc`` with the given counters.

    Args:
        root: The fake root.
        busy: The host's busy ticks (all in user).
        idle: The host's idle ticks.
        meminfo: The meminfo text; a full one by default.

    Returns:
        Path: ``root``.

    Raises:
        None
    """
    (root / "self").mkdir(parents=True, exist_ok=True)
    (root / "self" / "statm").write_text("1000 250 0 0 0 0 0")
    (root / "stat").write_text(f"cpu  {busy} 0 0 {idle} 0 0 0 0 0 0\ncpu0 1 0 0 1 0 0 0 0 0 0\n")
    full = "MemTotal: 1000 kB\nMemFree: 100 kB\nMemAvailable: 400 kB\n"
    text = meminfo if meminfo is not None else full
    (root / "meminfo").write_text(text)
    return root


def _cpu(monkeypatch: pytest.MonkeyPatch, *seconds: float) -> None:
    """Make the process's CPU time read each value in turn.

    Args:
        monkeypatch: The fixture.
        *seconds: User plus system CPU seconds, one for each reading.

    Returns:
        None

    Raises:
        None
    """
    readings = iter(seconds)
    monkeypatch.setattr(
        resource, "getrusage", lambda _who: SimpleNamespace(ru_utime=next(readings), ru_stime=0.0)
    )


def test_obs001_measures_cover_the_period_and_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """OBS-001, E.45 #37: CPU over the period, of one processor and of the host; memory now.

    Args:
        tmp_path: The fake root.
        monkeypatch: Sets the process's CPU time.

    Returns:
        None

    Raises:
        None
    """
    _cpu(monkeypatch, 1.0, 1.5)
    sampler = ResourceSampler(BOOT, _proc(tmp_path, 1000, 1000))
    first = sampler.sample(10.0)
    assert first.process_cpu_pct is None  # one reading is no share
    assert first.host_cpu_pct is None
    assert first.boot_id == UUID(BOOT)
    assert first.process_rss_bytes == 250 * os.sysconf("SC_PAGE_SIZE")
    assert first.host_memory_used_bytes == 600 * 1024
    assert first.host_memory_total_bytes == 1000 * 1024
    _proc(tmp_path, 1300, 1700)
    second = sampler.sample(20.0)
    assert second.process_cpu_pct == 5.0  # half a second of CPU in ten seconds
    assert second.host_cpu_pct == 30.0  # 300 busy of 1000 ticks


def test_obs001_missing_short_and_backward_give_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """OBS-001, invariant 1: a missing file, a short read, a counter that went back: no value.

    Args:
        tmp_path: The fake root.
        monkeypatch: Sets the process's CPU time.

    Returns:
        None

    Raises:
        None
    """
    assert ResourceSampler("", tmp_path / "none").sample(0.0) == Measures()
    _cpu(monkeypatch, 5.0, 4.0, 6.0)
    root = _proc(tmp_path, 1000, 1000, meminfo="MemTotal: 1000 kB\n")
    sampler = ResourceSampler("not a uuid", root)
    first = sampler.sample(0.0)
    assert first.boot_id is None
    assert first.host_memory_used_bytes is None  # no MemAvailable: a short read
    _proc(tmp_path, 900, 900)  # both counters went back
    back = sampler.sample(10.0)
    assert (back.process_cpu_pct, back.host_cpu_pct) == (None, None)
    (tmp_path / "stat").write_text("cpu  12")  # cut short
    short = sampler.sample(20.0)
    assert (short.process_cpu_pct, short.host_cpu_pct) == (20.0, None)
    assert parse_boot_id("") is None
