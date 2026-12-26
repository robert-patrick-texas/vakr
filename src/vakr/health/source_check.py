"""The ``inventory_source`` health check: do the pull and the report work? (META-017, E.43).

A failed pull changes nothing: vakr polls on with the inventory it has. So it
is a WARNING and never CRITICAL, and it says why. A plan that the timer left to
a person is a WARNING too (E.43 #14), and so are a report that hirdir did not take,
whole or in part (E.43 #32), settings that contradict each other, and an hourly run
that ended without a word, and a node whose partner took over. On a node without a source, and
on a peer, which gets its inventory from the primary, there is nothing to check.

Dependencies:
    vakr.inventory.source.kept: The record that a pull, an apply and a report write.
    vakr.health.service_check: The question to systemd about the timer.
    vakr.replication.conflict: Whether the partner was promoted after this node.
    vakr.query.text: Times as vakr shows them.

Safety:
    Reads one small file. The reason of a failure never holds a token.

Example:
    >>> judge(SourceRecord()).status.name
    'WARNING'
"""

from dataclasses import replace
from datetime import UTC, tzinfo

from vakr.config.loader import ConfigError, load_effective_config
from vakr.config.node import node_settings
from vakr.domain.plurals import counted
from vakr.health.access import unread
from vakr.health.model import CheckResult, Status
from vakr.health.service_check import ask_systemd
from vakr.inventory.source.files import FOLDER
from vakr.inventory.source.kept import RECORD_FILE, SourceRecord, read_record
from vakr.inventory.source.settings import source_problems, source_settings
from vakr.paths import InstallPaths
from vakr.ports.clock import SystemClock
from vakr.query.settings import zone_from_config
from vakr.query.text import display_zone, shown
from vakr.replication.conflict import conflict_at
from vakr.service.units import INVENTORY_SERVICE, INVENTORY_TIMER

NAME = "inventory_source"
_REMEMBERED = ("exit code 1", "exit code 4")
"""How ``vakr inventory sync`` ends when it has put the reason in its record. A person may have
settled that since, so the record counts and not the last run."""
OLD_PRIMARY = ("this node doesn't follow hirdir any more, because its partner was promoted; the "
               "replication check says what to do")  # fmt: skip


def check_source() -> CheckResult:
    """Say how the last pull and the last report went.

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
    if (node := node_settings(config)).is_peer:
        return CheckResult(NAME, Status.OK, "a peer gets its inventory from the primary")
    zone = display_zone(zone_from_config(config))
    two = conflict_at(paths.state_dir, node, SystemClock().now_utc(), zone)
    closed = unread(NAME, paths.state_dir / FOLDER / RECORD_FILE)
    if closed is not None or (two is not None and two.here):
        return closed or CheckResult(NAME, Status.WARNING, OLD_PRIMARY)
    record = read_record(paths.state_dir)
    if not settings.auto:  # a person applies each plan, so nothing is held back from the timer
        record = replace(record, held=None)
    reports = bool(settings.report_token)
    found = judge(record, zone, reports=reports)
    why = None
    if problems := source_problems(config):
        why = f"nothing is pulled from hirdir: {problems[0]}"
    elif found.status is Status.OK:
        why = timer_problem(auto=settings.auto, reports=reports, explained=record.run)
    return CheckResult(NAME, Status.WARNING, why) if why else found


def timer_problem(*, auto: bool, reports: bool = False, explained: str | None = None
                  ) -> str | None:  # fmt: skip
    """Say what is wrong with the hourly run that its own record can't say.

    Args:
        auto: The timer is meant to apply each plan.
        reports: The timer is meant to report to hirdir.
        explained: systemd's ID of the last failed run whose reason is in the record.

    Returns:
        str | None: That the timer is off although it has work, that systemd ended its last
        run, or that the last run could not write down why it failed; ``None`` when none is so,
        or where systemd doesn't run or answer.

    Raises:
        None
    """
    found = ask_systemd((INVENTORY_TIMER, INVENTORY_SERVICE)) or {}
    timer, run = found.get(INVENTORY_TIMER), found.get(INVENTORY_SERVICE)
    if timer is None or run is None:
        return None
    if timer.state != "active":
        if not (auto or reports):
            return None
        said = 'inventory.source.apply is "auto"' if auto else \
            "inventory.source.report_token is set"  # fmt: skip
        return (f"{said}, but {INVENTORY_TIMER} is off; run `sudo systemctl enable --now "
                f"{INVENTORY_TIMER}`")  # fmt: skip
    told = run.reason in _REMEMBERED
    if not run.failed or (told and run.run in ("", explained)):
        return None
    lost = (f", and could not write down why: the vakr user must be able to write in "
            f"{InstallPaths.from_environment().state_dir / FOLDER}") if told else ""  # fmt: skip
    return (f"the hourly run failed ({run.reason}){lost}; see `sudo journalctl -u "
            f"{INVENTORY_SERVICE}`")  # fmt: skip


def judge(record: SourceRecord, zone: tzinfo = UTC, *, reports: bool = False) -> CheckResult:
    """Judge the record of the last pull, the last apply and the last report.

    Args:
        record: The record.
        zone: The master time zone (TIME-002).
        reports: A report to hirdir is set up.

    Returns:
        CheckResult: WARNING before the first good pull, after a failed one, while the timer
        leaves a plan to a person, and where hirdir did not take all of the report; else OK.

    Raises:
        None
    """
    problems = [_pull_problem(record, zone)]
    if reports:
        problems += [_report_problem(record, zone), _refused(record)]
    if any(problems):
        return CheckResult(NAME, Status.WARNING, "; ".join(filter(None, problems)))
    applied = f"applied {shown(record.applied_at, zone, 'not yet')}"
    waits = f", {record.waiting} waiting" if record.waiting else ""
    told = f", reported {counted(record.reported, 'device')} {shown(record.reported_at, zone)}" \
        if reports else ""  # fmt: skip
    pulled = f"pulled {shown(record.pulled_at, zone)}"
    return CheckResult(NAME, Status.OK, f"{pulled}, {applied}{waits}{told}")


def _pull_problem(record: SourceRecord, zone: tzinfo) -> str | None:
    """Say what is wrong with the last pull, or with the plan of it.

    Args:
        record: The record.
        zone: The master time zone (TIME-002).

    Returns:
        str | None: The problem, or ``None``.

    Raises:
        None
    """
    if record.error is not None:
        since = f"last good one: {shown(record.pulled_at, zone)}"
        return f"the last pull from hirdir failed: {record.error} ({since}; polling goes on)"
    if record.pulled_at is None:
        return "nothing pulled from hirdir yet; run `vakr inventory pull`"
    if record.held is not None:
        return (f"the timer applied nothing: {record.held}; read `vakr inventory plan`, then run "
                "`vakr inventory apply`")  # fmt: skip
    return None


def _report_problem(record: SourceRecord, zone: tzinfo) -> str | None:
    """Say why the last report failed, or that there was none yet (E.43 #32).

    Args:
        record: The record.
        zone: The master time zone (TIME-002).

    Returns:
        str | None: The problem; ``None`` also where nothing could be reported yet.

    Raises:
        None
    """
    if record.report_error is not None and record.report_error == record.error:
        return None  # the pull failed for the same reason, such as a hirdir that is down
    if record.report_error is not None:
        since = f"last good one: {shown(record.reported_at, zone)}"
        return f"the last report to hirdir failed: {record.report_error} ({since})"
    if record.reported_at is None and record.pulled_at is not None:
        return "nothing reported to hirdir yet; run `vakr inventory report`"
    return None


def _refused(record: SourceRecord) -> str | None:
    """Name the devices that hirdir did not take from the last report (E.43 #32).

    Args:
        record: The record.

    Returns:
        str | None: How many, the first of them, and what to do; ``None`` when it took all.

    Raises:
        None
    """
    if not record.refused:
        return None
    more = record.refused - len(record.refused_first)
    named = "; ".join(record.refused_first) + (f"; and {more} more" if more > 0 else "")
    refused = counted(record.refused, "device")
    return (f"hirdir did not take {refused} of the last report: {named}; run "
            "`vakr inventory pull` and `report`, or correct them in hirdir")  # fmt: skip
