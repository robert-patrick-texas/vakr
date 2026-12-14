"""The ``inventory_source`` health check: did the last pull from hirdir work? (META-017, E.43).

A failed pull changes nothing: vakr polls on with the inventory it has. So it
is a WARNING and never CRITICAL, and it says why. On a node without a source,
and on a peer, which gets its inventory from the primary, there is nothing to
check.

Dependencies:
    vakr.inventory.source.kept: The record that a pull writes.
    vakr.query.text: Times as vakr shows them.

Safety:
    Reads one small file. The reason of a failed pull never holds the token.

Example:
    >>> judge(SourceRecord()).status.name
    'WARNING'
"""

from datetime import UTC, tzinfo

from vakr.config.loader import ConfigError, load_effective_config
from vakr.config.node import node_settings
from vakr.health.model import CheckResult, Status
from vakr.inventory.source.kept import SourceRecord, read_record
from vakr.inventory.source.settings import source_settings
from vakr.paths import InstallPaths
from vakr.query.settings import zone_from_config
from vakr.query.text import display_zone, shown

NAME = "inventory_source"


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
    if source_settings(config) is None:
        return CheckResult(NAME, Status.OK, "no inventory source; vakr works alone")
    if node_settings(config).is_peer:
        return CheckResult(NAME, Status.OK, "a peer gets its inventory from the primary")
    return judge(read_record(paths.state_dir), display_zone(zone_from_config(config)))


def judge(record: SourceRecord, zone: tzinfo = UTC) -> CheckResult:
    """Judge the record of the last pull and the last apply.

    Args:
        record: The record.
        zone: The master time zone (TIME-002).

    Returns:
        CheckResult: WARNING before the first good pull and after a failed one, else OK.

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
    applied = f"applied {shown(record.applied_at, zone, 'not yet')}"
    waits = f", {record.waiting} waiting" if record.waiting else ""
    return CheckResult(NAME, Status.OK, f"pulled {shown(record.pulled_at, zone)}, {applied}{waits}")
