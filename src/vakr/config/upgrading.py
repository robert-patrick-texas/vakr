"""``vakr config upgrade``: migrate every operator file after a package upgrade.

The package's install script and ``vakr self-update`` run this. It rewrites
``config.toml``, the drop-ins, and the inventory file for the release's
``config_version``, or none of them: one diff, one backup, and one refusal
when any file does not migrate or is not valid afterwards (CFGM-002,
CFGM-003, CFGM-007). It then records the release, so ``new-options`` knows
the previous one (CFGM-004).

Dependencies:
    vakr.lifecycle.configmerge: The migrations, backup, and atomic writes.
    vakr.inventory: Where the inventory file is, and its own checks.
    vakr.query.settings: The master time zone, in which backups are named.

Safety:
    ``--dry-run`` writes nothing. The inventory file is read once, bounded
    (E.26), and checked without credentials or storage, so neither can stop
    an update. Messages name files, lines, and keys, never secrets.

Example:
    $ vakr config upgrade --dry-run
    dry run: 0 file(s) would change; nothing written
"""

import argparse
import sys
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

from vakr.config import project
from vakr.config.commands import report
from vakr.config.loader import EffectiveConfig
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
from vakr.version import UNKNOWN_VERSION, get_version


def inventory_records(config_dir: Path) -> list[RecordFile]:
    """Find the inventory file, to upgrade it with the other operator files.

    Args:
        config_dir: Operator configuration directory.

    Returns:
        list[RecordFile]: The file; empty when there is none, or when the
        configuration that locates it is invalid, which stops the upgrade.

    Raises:
        UpgradeError: If the file is unreadable or too large (E.26).
        OSError: If an operator file cannot be read.
    """
    # Lazy imports: vakr.inventory imports vakr.config.
    from vakr.inventory.errors import InventoryError
    from vakr.inventory.files import check_size, parse_inventory, read_raw
    from vakr.inventory.settings import configured_path
    from vakr.inventory.validate import file_problems

    found = project.inspect(config_dir)
    if found.issues:
        return []
    path = configured_path(EffectiveConfig(found.nested()), config_dir)

    def located(issues: Iterable) -> list[Issue]:
        """Name the file in the inventory's own problems.

        Args:
            issues: Inventory problems, by path inside the file.

        Returns:
            list[Issue]: The same problems as the upgrade reports them.

        Raises:
            None
        """
        return [Issue(Origin(str(path)), i.path, i.reason) for i in issues]

    def check(after: bytes) -> list[Issue]:
        """Check the migrated inventory with the checks the file alone decides.

        Args:
            after: Its new content, which longer key names may have made larger.

        Returns:
            list[Issue]: Problems; any one refuses the upgrade.

        Raises:
            None
        """
        try:
            check_size(after, path.name)
            return located(file_problems(parse_inventory(after, path.name)))
        except InventoryError as exc:
            return located(exc.issues)

    try:
        raw = read_raw(path)
    except InventoryError as exc:
        raise UpgradeError(located(exc.issues)) from None
    return [] if raw is None else [RecordFile(Layer(path, raw), check)]


def run_upgrade(args: argparse.Namespace) -> int:
    """Apply pending config migrations, the inventory file's too, then record the release.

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
                         records=inventory_records(layout.config_dir), dry_run=args.dry_run,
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
