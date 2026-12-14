"""The ``inventory_source`` health check: did the last pull from hirdir work? (META-017, E.43).

A failed pull changes nothing: vakr polls on with the inventory it has. So it
is a WARNING and never CRITICAL, and it says why. A plan that the timer left to
a person is a WARNING too (E.43 #14), and so are settings that contradict each
other and an hourly run that ended without a word. On a node without a source, and
on a peer, which gets its inventory from the primary, there is nothing to check.

Dependencies:
    vakr.inventory.source.kept: The record that a pull writes.
    vakr.health.service_check: The question to systemd about the timer.
    vakr.query.text: Times as vakr shows them.

Safety:
    Reads one small file. The reason of a failed pull never holds the token.

Example:
    >>> judge(SourceRecord()).status.name
    'WARNING'
"""

from dataclasses import replace
from datetime import UTC, tzinfo

from vakr.config.loader import ConfigError, load_effective_config
from vakr.config.node import node_settings
from vakr.health.model import CheckResult, Status
from vakr.health.service_check import ask_systemd
from vakr.inventory.source.kept import SourceRecord, read_record
from vakr.inventory.source.settings import source_problems, source_settings
from vakr.paths import InstallPaths
from vakr.query.settings import zone_from_config
from vakr.query.text import display_zone, shown
from vakr.service.units import INVENTORY_SERVICE, INVENTORY_TIMER

NAME = "inventory_source"
_REMEMBERED = ("exit code 1", "exit code 4")
"""How ``vakr inventory sync`` ends when it has put the reason in its record. A person may have
settled that since, so the record counts and not the last run."""


def check_source() -> CheckResult:
    """Say how the last pull went.

    Args:
        None

    Returns:
        CheckResult: As the module docstring describes.

    Raises:
        None
    """
    paths = InstallPaths.from_environment()
    if not paths.state_dir.exists(follow_symlinks=False):
        return CheckResult(NAME, Status.OK, f"no {paths.state_dir}; not an installed vakr node")
    try:
        config = load_effective_config(paths.config_dir)
    except ConfigError:
        return CheckResult(NAME, Status.UNKNOWN, "the configuration cannot be read; see config")
    if (settings := source_settings(config)) is None:
        return CheckResult(NAME, Status.OK, "no inventory source; vakr works alone")
    if node_settings(config).is_peer:
        return CheckResult(NAME, Status.OK, "a peer gets its inventory from the primary")
    record = read_record(paths.state_dir)
    if not settings.auto:  # a person applies each plan, so nothing is held back from the timer
        record = replace(record, held=None)
    found = judge(record, display_zone(zone_from_config(config)))
    why = None
    if problems := source_problems(config):
        why = f"nothing is pulled from hirdir: {problems[0]}"
    elif found.status is Status.OK:
        why = timer_problem(auto=settings.auto)
    return CheckResult(NAME, Status.WARNING, why) if why else found


def timer_problem(*, auto: bool) -> str | None:
    """Say what is wrong with the hourly run that its own record can't say.

    Args:
        auto: The timer is meant to apply each plan.

    Returns:
        str | None: That the timer is off although it should apply, or that systemd ended its
        last run; ``None`` when neither is so, or where systemd doesn't run or answer.

    Raises:
        None
    """
    found = ask_systemd((INVENTORY_TIMER, INVENTORY_SERVICE)) or {}
    timer, run = found.get(INVENTORY_TIMER), found.get(INVENTORY_SERVICE)
    if timer is None or run is None:
        return None
    if timer.state != "active":
        return (f'inventory.source.apply is "auto", but {INVENTORY_TIMER} is off; run `sudo '
                f"systemctl enable --now {INVENTORY_TIMER}`") if auto else None  # fmt: skip
    if not run.failed or run.reason in _REMEMBERED:
        return None
    return f"the hourly run failed ({run.reason}); see `sudo journalctl -u {INVENTORY_SERVICE}`"


def judge(record: SourceRecord, zone: tzinfo = UTC) -> CheckResult:
    """Judge the record of the last pull and the last apply.

    Args:
        record: The record.
        zone: The master time zone (TIME-002).

    Returns:
        CheckResult: WARNING before the first good pull, after a failed one, and while the
        timer leaves a plan to a person; else OK.

    Raises:
        None
    """
    if record.error is not None:
        since = f"last good one: {shown(record.pulled_at, zone)}"
        why = f"the last pull from hirdir failed: {record.error} ({since}; polling goes on)"
        return CheckResult(NAME, Status.WARNING, why)
    if record.pulled_at is None:
        return CheckResult(NAME, Status.WARNING, "nothing pulled from hirdir yet; run "
                                                 "`vakr inventory pull`")  # fmt: skip
    if record.held is not None:
        why = (f"the timer applied nothing: {record.held}; read `vakr inventory plan`, then run "
               "`vakr inventory apply`")  # fmt: skip
        return CheckResult(NAME, Status.WARNING, why)
    applied = f"applied {shown(record.applied_at, zone, 'not yet')}"
    waits = f", {record.waiting} waiting" if record.waiting else ""
    return CheckResult(NAME, Status.OK, f"pulled {shown(record.pulled_at, zone)}, {applied}{waits}")
