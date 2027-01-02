"""Self-health check of the collector's own state, with its reasons (OPS-001, OBS-002, E.44, E.95).

The collector writes ``trouble.json`` beside its spool at every health tick:
its state, why it is not healthy, and its recent problems. This check reads
it, so ``vakr check health`` says what the Health page says:

- OK: not an installed node, no report yet, a healthy collector, one that
  stopped cleanly less than ``STALE_S`` ago, one that systemd has just started or
  starts, or a retired one that is stopped;
- WARNING: a collector that reported once and does not run any more, whoever stopped it
  (E.95): nothing polls the devices, and no other check says so. Also one that systemd
  tries in vain to start, and one that runs and sends no report. ``collector_running``
  has the words. One that systemd gave up on is left to the ``services`` check, which is
  CRITICAL then;
- WARNING: a degraded or overloaded collector, with its reasons; a retired
  collector that still runs; and one that was added and never reported
  (``vakr.health.retired_check``, MPOS-012, MPOS-013);
- UNKNOWN: this account may not read the spool folder (E.73 #4).

Collector trouble is the collector's condition, never a device's (invariant 2).

Dependencies:
    vakr.app.collector.problems: The ``trouble.json`` reader.
    vakr.ingest.settings, vakr.config.loader, vakr.paths: Where the spools are.
    vakr.domain.polls: ``TROUBLED``, the states that warn.
    vakr.health.collector_running: What systemd says of a collector without a current report.

Safety:
    Read-only. Reasons hold counts and kind codes; no addresses or secrets.

Example:
    $ vakr check health
    VAKR WARNING - ...; collector: degraded: 12 collector-side failures in the last 60 s ...
"""

from pathlib import Path

from vakr.app.collector.problems import TroubleReport, read_trouble
from vakr.config.loader import load_effective_config
from vakr.config.node import node_settings
from vakr.domain.enums import CollectorState
from vakr.domain.polls import TROUBLED
from vakr.domain.timestamps import to_epoch_us
from vakr.health.access import unread
from vakr.health.collector_running import Silence, silence
from vakr.health.model import CheckResult, Status
from vakr.health.retired_check import late_trouble, own_is_retired, retired_trouble
from vakr.ingest.settings import SpoolSettings
from vakr.paths import InstallPaths
from vakr.ports.clock import SystemClock

NAME = "collector"
STALE_S = 180.0
"""A report older than this is not the collector's current state (three health ticks)."""


def read_reports(paths: InstallPaths | None = None) -> list[TroubleReport]:
    """Read every collector's ``trouble.json`` on this node.

    Args:
        paths: Install layout; from the environment by default.

    Returns:
        list[TroubleReport]: One per spool directory with a readable report.

    Raises:
        ValidationError: If the ``[spool]`` settings are invalid.
        OSError: If the configuration cannot be read.
    """
    paths = paths or InstallPaths.from_environment()
    if not paths.state_dir.exists():
        return []
    root = _spools(paths)
    dirs: list[Path] = sorted(d for d in root.iterdir() if d.is_dir()) if root.is_dir() else []
    return [r for d in dirs if (r := read_trouble(d)) is not None]


def _spools(paths: InstallPaths) -> Path:
    """Return the folder of every collector's spool directory.

    Args:
        paths: The install layout.

    Returns:
        Path: The folder; it may not exist yet.

    Raises:
        ValidationError: If the ``[spool]`` settings are invalid.
        OSError: If the configuration cannot be read.
    """
    config = load_effective_config(paths.config_dir, strict=False)
    return SpoolSettings.from_config(config, paths).root


def judge(report: TroubleReport, now_us: int) -> CheckResult:
    """Rank one collector's report.

    Args:
        report: The report.
        now_us: Current time.

    Returns:
        CheckResult: As the module docstring describes.

    Raises:
        None
    """
    age_s = (now_us - report.taken_us) / 1e6
    if age_s > STALE_S:
        return CheckResult(NAME, Status.OK, f"no report for {age_s:.0f} s")
    if report.state not in TROUBLED:
        word = "stopped" if report.state == CollectorState.UNAVAILABLE else report.state
        return CheckResult(NAME, Status.OK, word)
    why = "; ".join(report.reasons) or "no reason given"
    return CheckResult(NAME, Status.WARNING, f"{report.state}: {why}")


def check_collector() -> CheckResult:
    """Check every collector's own state on this node.

    Args:
        None

    Returns:
        CheckResult: The worst collector's result; prefixed by its ID when
        there are several.

    Raises:
        None
    """
    paths = InstallPaths.from_environment()
    if not paths.state_dir.exists():
        return CheckResult(NAME, Status.OK, f"no {paths.state_dir}; not an installed vakr node")
    if (closed := unread(NAME, _spools(paths))) is not None:
        return closed
    reports = read_reports(paths)
    silent = _silence(reports, paths)
    own = _own(reports, None if silent is None or own_is_retired(paths) else silent.text)
    retired = retired_trouble(NAME, paths, own_runs=silent is None or silent.runs)
    found = [t for t in (retired, late_trouble(NAME, paths)) if t is not None]
    if not found:
        return own
    first = [] if own.status is Status.OK else [own]
    return CheckResult(NAME, (first or found)[0].status,
                       "; ".join(t.summary for t in (*first, *found)))  # fmt: skip


def _silence(reports: list[TroubleReport], paths: InstallPaths) -> Silence | None:
    """Say why this node's collector has no current report.

    The newest report counts: the folder of an older collector ID stays on a node that was
    built again. One from the future was written before the clock was set back, so it says
    nothing of now.

    Args:
        reports: The report in each folder.
        paths: The install layout.

    Returns:
        Silence | None: ``None`` when it never reported, reports, or has just started.

    Raises:
        None
    """
    now_us = to_epoch_us(SystemClock().now_utc())
    ages = [(now_us - r.taken_us) / 1e6 for r in reports]
    past = [age for age in ages if age >= -STALE_S]
    if not ages or (past and min(past) <= STALE_S):
        return None
    try:
        peer = node_settings(load_effective_config(paths.config_dir, strict=False)).is_peer
    except OSError, ValueError:
        peer = False
    return silence(min(past) if past else max(ages), peer=peer)


def _own(reports: list[TroubleReport], trouble: str | None) -> CheckResult:
    """Judge the collectors that run on this node by their own reports.

    Args:
        reports: The report in each folder.
        trouble: Why there is no current report, if that is wrong.

    Returns:
        CheckResult: The worst one's result.

    Raises:
        None
    """
    if not reports:
        return CheckResult(NAME, Status.OK, "no report yet")
    if trouble is not None:
        return CheckResult(NAME, Status.WARNING, trouble)
    now_us = to_epoch_us(SystemClock().now_utc())
    results = [(r, judge(r, now_us)) for r in reports]
    report, result = max(results, key=lambda rr: rr[1].status is Status.WARNING)
    if len(results) == 1:
        return result
    return CheckResult(NAME, result.status, f"{report.collector_id[:8]}: {result.summary} "
                       f"({len(results)} collectors)")  # fmt: skip
