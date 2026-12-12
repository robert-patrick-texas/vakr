"""``vakr config upgrade``: migrate every operator file after a package upgrade.

The package's install script and ``vakr self-update`` run this. It rewrites
``config.toml``, the drop-ins, the inventory file, and ``policies.toml`` for
the release's ``config_version``, or none of them: one diff, one backup, and
one refusal when any file does not migrate or is not valid afterwards
(CFGM-002, CFGM-003, CFGM-007). It then records the release, so
``new-options`` knows the previous one (CFGM-004).

Dependencies:
    vakr.lifecycle.configmerge: The migrations, backup, and atomic writes.
    vakr.config.records: The bounded read of the files of records.
    vakr.inventory.settings, vakr.policy.files: Where they are, and their checks.
    vakr.query.settings: The master time zone, in which backups are named.

Safety:
    ``--dry-run`` writes nothing. A file of records is read once, bounded
    (E.26), and checked without credentials or storage, so neither can stop
    an update. Messages name files, lines, and keys, never secrets.

Example:
    $ vakr config upgrade --dry-run
    dry run: 0 file(s) would change; nothing written
"""

import argparse
import sys
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path

from vakr.config import project
from vakr.config.commands import report
from vakr.config.loader import EffectiveConfig
from vakr.config.records import RecordsError, read_bounded
from vakr.lifecycle.configmerge import (
    Issue,
    Layer,
    Origin,
    RecordFile,
    UpgradeError,
    record_version,
    upgrade,
)
from vakr.paths import InstallPaths
from vakr.policy.errors import PolicyIssue
from vakr.version import UNKNOWN_VERSION, get_version


def record_files(config_dir: Path) -> list[RecordFile]:
    """List the files of records that share the options' version and migrations (CFGM-007).

    Args:
        config_dir: Operator configuration directory.

    Returns:
        list[RecordFile]: The files that exist; empty when the configuration
        that locates them is invalid, which stops the upgrade anyway.

    Raises:
        UpgradeError: If a file is unreadable or too large (E.26).
        OSError: If an operator file cannot be read.
    """
    # Lazy imports: both packages import vakr.config.
    from vakr.inventory import settings as inventory
    from vakr.policy import files as policies

    found = project.inspect(config_dir)
    if found.issues:
        return []
    config = EffectiveConfig(found.nested())
    joined = (
        (inventory.configured_path(config, config_dir), inventory.content_problems),
        (config_dir / policies.POLICIES_FILE, policies.content_problems),
    )
    return [record for path, check in joined if (record := _record_file(path, check))]


def _record_file(
    path: Path, problems: Callable[[bytes], Sequence[PolicyIssue]]
) -> RecordFile | None:
    """Read one file of records for the upgrade.

    Args:
        path: The file.
        problems: Finds the problems of its content, by path inside the file.

    Returns:
        RecordFile | None: The file, or ``None`` when it does not exist.

    Raises:
        UpgradeError: If the file is unreadable or too large.
    """
    origin = Origin(str(path))
    try:
        raw = read_bounded(path)
    except RecordsError as exc:
        raise UpgradeError([Issue(origin, exc.key, exc.reason)]) from None
    if raw is None:
        return None
    return RecordFile(
        Layer(path, raw), lambda after: [Issue(origin, i.path, i.reason) for i in problems(after)]
    )


def run_upgrade(args: argparse.Namespace) -> int:
    """Apply pending config migrations to every operator file, then record the release.

    Args:
        args: ``config_dir`` and ``dry_run``.

    Returns:
        int: 0 on success (including nothing to do), 1 when the upgrade is
        refused or fails; operator files are then unchanged.

    Raises:
        None
    """
    from vakr.query.settings import read_zone  # vakr.query imports vakr.config

    paths = InstallPaths.from_environment()
    layout = project.layout(args.config_dir or paths.config_dir)
    catalog = project.catalog()
    now = datetime.now(read_zone(layout.config_dir)[0])  # the backup's name (ADR-039)
    try:
        result = upgrade(catalog, project.migrations(), layout, project.backup_root(paths),
                         records=record_files(layout.config_dir), dry_run=args.dry_run,
                         now=now)  # fmt: skip
    except UpgradeError as exc:
        report(exc.issues, "config upgrade refused, operator files unchanged")
        return 1
    except OSError as exc:
        print(f"config upgrade failed, operator files unchanged: {exc}", file=sys.stderr)
        return 1
    sys.stdout.write(result.diff)
    if result.dry_run:
        print(f"dry run: {len(result.changes)} file(s) would change; nothing written")
        return 0
    if result.changes:
        count = len(result.changes)
        print(f"upgraded {count} file(s) to config_version {catalog.config_version}")
        print(f"backup: {result.backup}")
    else:
        print(f"configuration already at config_version {catalog.config_version}")
    return _record_release(paths)


def _record_release(paths: InstallPaths) -> int:
    """Record the running release so ``new-options`` knows the previous one.

    Args:
        paths: Installation layout.

    Returns:
        int: 0 when recorded (or skipped for an unbuilt checkout), 1 when the
        state file cannot be written.

    Raises:
        None
    """
    version = get_version()
    if version == UNKNOWN_VERSION:
        print("note: vakr is not installed as a package; release not recorded")
        return 0
    try:
        record_version(project.state_path(paths), version)
    except OSError as exc:
        print(f"could not record the deployed release: {exc}", file=sys.stderr)
        return 1
    return 0
