"""``vakr config upgrade``: migrate every operator file after a package upgrade.

The package's install script and ``vakr self-update`` run this. It rewrites
``config.toml``, the drop-ins, the inventory file, and ``policies.toml`` for
the release's ``config_version``, or none of them: one diff, one backup, and
one refusal when any file does not migrate or is not valid afterwards
(CFGM-002, CFGM-003, CFGM-007). It then records the release, so
``new-options`` knows the previous one (CFGM-004).

Dependencies:
    vakr.lifecycle.configmerge: The migrations, backup, and atomic writes.
    vakr.config.records: The size bound and the version of a file of records.
    vakr.domain.renamed_keys: The old name of a key, for a file that is refused.
    vakr.inventory.settings, vakr.policy.files: Where they are, and their checks.
    vakr.query.settings: The master time zone, in which backups are named.

Safety:
    ``--dry-run`` writes nothing. A file of records is read once, bounded
    (E.26), and checked without credentials or storage, so neither can stop
    an update. A file outside the configuration directory is not opened
    unless a person asks for it: a rollback restores that directory only, and
    the previous release's collector does not start on a newer inventory.
    Messages name files, lines, and keys, never secrets.

Example:
    $ vakr config upgrade --dry-run
    dry run: 0 files would change; nothing written
"""

import argparse
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from vakr.config import project
from vakr.config.commands import print_warnings, report
from vakr.config.loader import EffectiveConfig
from vakr.config.records import MAX_FILE_BYTES, stated_version
from vakr.domain.plurals import counted
from vakr.domain.renamed_keys import former
from vakr.lifecycle.configmerge import (
    Issue,
    NotRestoredError,
    Origin,
    RecordFile,
    UpgradeError,
    is_inside,
    line_of,
    record_version,
    upgrade,
)
from vakr.paths import InstallPaths
from vakr.policy.errors import PolicyIssue
from vakr.service.units import EX_CONFIG
from vakr.version import UNKNOWN_VERSION, get_version

OUTSIDE = "--include-outside"
"""The option that upgrades files outside the configuration directory too."""


def record_files(config: EffectiveConfig, config_dir: Path) -> list[RecordFile]:
    """List the files of records that share the options' version and migrations (CFGM-007).

    Args:
        config: The effective configuration, which locates the inventory.
        config_dir: Operator configuration directory.

    Returns:
        list[RecordFile]: The files, whether they exist or not.

    Raises:
        None
    """
    # Lazy imports: both packages import vakr.config.
    from vakr.inventory import settings as inventory
    from vakr.policy import files as policies

    joined: tuple[tuple[Path, Callable[[Mapping[str, Any]], Sequence[PolicyIssue]]], ...] = (
        (inventory.configured_path(config, config_dir), inventory.content_problems),
        (config_dir / policies.POLICIES_FILE, policies.content_problems),
    )
    return [_record_file(path, problems) for path, problems in joined]


def _record_file(
    path: Path, problems: Callable[[Mapping[str, Any]], Sequence[PolicyIssue]]
) -> RecordFile:
    """Describe one file of records for the upgrade.

    Args:
        path: The file.
        problems: Finds the problems of its content, by path inside the file.

    Returns:
        RecordFile: The file, whose problems name it.

    Raises:
        None
    """
    return RecordFile(
        path,
        lambda document: [located(path, document.lines, i) for i in problems(document.data)],
        MAX_FILE_BYTES,
    )


def located(path: Path, lines: Mapping[str, int], found: PolicyIssue) -> Issue:
    """Word a problem of a migrated file by the line and the key that the operator's file has.

    Args:
        path: The file.
        lines: The line of each key in the file as it is.
        found: The problem, at the path that the key has after the migration.

    Returns:
        Issue: The problem, with the key's old name where the file has that one.

    Raises:
        None
    """
    table, _, leaf = found.path.rpartition(".")
    old = former(leaf.partition("[")[0])  # a list's element has no line of its own
    if old and (line := lines.get(f"{table}.{old}")):
        return Issue(Origin(str(path), line), found.path, f"{found.reason}; its old name is {old}")
    return Issue(Origin(str(path), line_of(lines, found.path)), found.path, found.reason)


def old_record_notes(config: EffectiveConfig, config_dir: Path) -> list[str]:
    """Say which files of records ``vakr config upgrade`` would rewrite.

    Args:
        config: The effective configuration.
        config_dir: Operator configuration directory.

    Returns:
        list[str]: One note for each older file, as for an older ``config.toml``.

    Raises:
        None
    """
    notes = []
    for record in record_files(config, config_dir):
        version = stated_version(record.path)
        if version is not None and version < project.catalog().config_version:
            option = "" if is_inside(record.path, config_dir) else f" {OUTSIDE}"
            command = f"vakr config upgrade{option}"
            notes.append(f"note: {record.path} is at config_version {version}; run `{command}`")
    return notes


def run_upgrade(args: argparse.Namespace) -> int:
    """Apply pending config migrations to every operator file, then record the release.

    Args:
        args: ``config_dir``, ``dry_run``, and ``include_outside``.

    Returns:
        int: 0 on success (including nothing to do), 78 when a file is
        refused, 1 when anything else fails; operator files are then unchanged.

    Raises:
        None
    """
    from vakr.config.edit_records import sound_config  # it imports this module
    from vakr.query.settings import read_zone  # vakr.query imports vakr.config

    paths = InstallPaths.from_environment()
    layout = project.layout(args.config_dir or paths.config_dir)
    catalog = project.catalog()
    now = datetime.now(read_zone(layout.config_dir)[0])  # the backup's name (ADR-039)
    try:
        # A wrong inventory.file locates the default file, and the upgrade refuses it first.
        config = sound_config(project.inspect(layout.config_dir))
        result = upgrade(catalog, project.migrations(), layout, project.backup_root(paths),
                         records=record_files(config, layout.config_dir), dry_run=args.dry_run,
                         include_outside=args.include_outside, now=now)  # fmt: skip
    except UpgradeError as exc:
        report(exc.issues, "config upgrade refused, operator files unchanged")
        return EX_CONFIG
    except OSError as exc:
        lost = isinstance(exc, NotRestoredError)
        state = "some files changed" if lost else "operator files unchanged"
        print(f"config upgrade failed, {state}: {exc}", file=sys.stderr)
        return 1
    sys.stdout.write(result.diff)
    for path in result.left:
        print(f"note: {path} is outside {layout.config_dir}, so it was not checked or upgraded; "
              "vakr reads an older file as it is. To rewrite it, run "
              f"`vakr config upgrade {OUTSIDE}`")  # fmt: skip
    print_warnings(_advice(layout.config_dir, result.left))
    if result.dry_run:
        print(f"dry run: {counted(len(result.changes), 'file')} would change; nothing written")
        return 0
    if result.changes:
        count = len(result.changes)
        print(f"upgraded {counted(count, 'file')} to config_version {catalog.config_version}")
        print(f"backup: {result.backup}")
    else:
        print(f"configuration already at config_version {catalog.config_version}")
    return _record_release(paths)


def _advice(config_dir: Path, left: Sequence[Path]) -> list[str]:
    """Return what to say about the inventory file that stops no upgrade (E.41 #6).

    Args:
        config_dir: The configuration directory.
        left: Files outside it, which the upgrade did not open.

    Returns:
        list[str]: The lines; empty when the file was not opened.

    Raises:
        OSError: If an operator file cannot be read.
    """
    from vakr.inventory import settings  # vakr.inventory imports vakr.config

    found = project.inspect(config_dir)
    config = EffectiveConfig(found.nested())
    if found.issues or settings.configured_path(config, config_dir) in left:
        return []
    return settings.inventory_warnings(config, config_dir)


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
