r"""Upgrade operator files to the current ``config_version``, all or nothing.

Self-update runs this after installing a release (UPD-002). It applies every
pending migration to every operator file, keeping comments and formatting,
validates the result as a whole, and only then writes: backup first, then
each file atomically. Any migration or validation failure raises before a
single byte changes, so self-update can abort before restarting services
(CFGM-002, CFGM-003, CFGM-T02, CFGM-T03, CFGM-T05).

Files of records, such as an inventory of devices, go through the same
migrations in the same upgrade, as ``RecordFile`` (CFGM-007). Their content
is no option, so the project passes the check that a migrated one must pass.

Dependencies:
    documents: Reads and migrates one file, comments kept.
    diffs: The unified diff shown to the operator.

Safety:
    ``dry_run`` computes the diff without writing anything. Files that are
    already current are never rewritten.

Example:
    >>> import tempfile
    >>> from vakr.lifecycle.configmerge.values import ValueSpec
    >>> from vakr.lifecycle.configmerge.catalog import Option
    >>> etc = Path(tempfile.mkdtemp())
    >>> _ = (etc / "config.toml").write_text('[update]\nchannel = "stable"\n')
    >>> option = Option("update.channel", ValueSpec("str"), "", "1.0.0", "live", "Channel.")
    >>> result = upgrade(Catalog(1, [option]), (), ConfigLayout(etc), etc / "bk", dry_run=True)
    >>> result.diff.splitlines()[3]
    '+config_version = 1'
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .catalog import Catalog
from .diffs import unified_diff
from .documents import read_document
from .fileio import commit
from .layering import load_config
from .migrations import Migration
from .model import ConfigLayout, Issue, Layer, read_layers


class UpgradeError(Exception):
    """The upgrade was refused; operator files are unchanged.

    Attributes:
        issues: Every problem found, formatted ``file:line: key: message``.
    """

    def __init__(self, issues: Sequence[Issue]) -> None:
        """Record the problems that stopped the upgrade.

        Args:
            issues: Problems found while migrating or validating.

        Returns:
            None

        Raises:
            None
        """
        self.issues = tuple(issues)
        super().__init__(f"{len(self.issues)} problem(s); operator files unchanged")


@dataclass(frozen=True, slots=True)
class RecordFile:
    """A file of records that shares the options' version and migrations (CFGM-007).

    Attributes:
        layer: The file.
        check: Finds the problems of its content at the current version.
    """

    layer: Layer
    check: Callable[[bytes], Sequence[Issue]]


@dataclass(frozen=True, slots=True)
class FileChange:
    """New content for one operator file.

    Attributes:
        path: The file.
        before: Original bytes, or ``None`` when the file is new.
        after: New bytes.
    """

    path: Path
    before: bytes | None
    after: bytes

    def diff(self) -> str:
        """Render a unified diff of the change.

        Args:
            None

        Returns:
            str: Diff text, ending with a newline.

        Raises:
            None
        """
        before = (self.before or b"").decode("utf-8")
        return unified_diff(before, self.after.decode("utf-8"), str(self.path))


@dataclass(frozen=True, slots=True)
class UpgradeResult:
    """Outcome of an upgrade or dry run.

    Attributes:
        changes: Files that changed (or would change).
        backup: Backup directory, or ``None`` for dry runs and no-ops.
        dry_run: Whether nothing was written on purpose.
    """

    changes: tuple[FileChange, ...]
    backup: Path | None
    dry_run: bool

    @property
    def diff(self) -> str:
        """Concatenate the diffs of every changed file.

        Args:
            None

        Returns:
            str: Unified diff text; empty when nothing changes.

        Raises:
            None
        """
        return "".join(change.diff() for change in self.changes)


def plan_upgrade(
    catalog: Catalog,
    migrations: Sequence[Migration],
    layers: Sequence[Layer],
    records: Sequence[RecordFile] = (),
) -> tuple[FileChange, ...]:
    """Compute the migrated content of every out-of-date file, without writing.

    Args:
        catalog: Option catalog.
        migrations: Full migration chain.
        layers: Current operator files.
        records: Files of records that migrate with them.

    Returns:
        tuple[FileChange, ...]: One change per file not already at the
        current ``config_version``.

    Raises:
        UpgradeError: If the current files cannot be migrated, or the
            migrated configuration or a migrated record file is invalid.
    """
    before = load_config(catalog, migrations, layers)
    if before.issues:
        raise UpgradeError(before.issues)
    changes = [change for layer in layers if (change := _migrate(catalog, migrations, layer))]
    replaced = {change.path: change.after for change in changes}
    candidate = [Layer(layer.path, replaced.get(layer.path, layer.raw)) for layer in layers]
    after = load_config(catalog, migrations, candidate)
    if after.issues:
        raise UpgradeError(after.issues)
    for record in records:
        # A current file is not rewritten, so its content is not this upgrade's business.
        if change := _migrate(catalog, migrations, record.layer):
            if issues := record.check(change.after):
                raise UpgradeError(issues)
            changes.append(change)
    return tuple(changes)


def _migrate(catalog: Catalog, migrations: Sequence[Migration], layer: Layer) -> FileChange | None:
    """Migrate one file's text and stamp the current ``config_version``.

    Args:
        catalog: Option catalog.
        migrations: Full migration chain.
        layer: The file.

    Returns:
        FileChange | None: The change, or ``None`` when the file already
        states the current version.

    Raises:
        UpgradeError: If the file cannot be read or migrated.
    """
    document = read_document(layer, migrations, catalog.config_version)
    if document.issues:
        raise UpgradeError(document.issues)
    if document.migrated is None:
        return None
    return FileChange(layer.path, layer.raw, document.migrated.encode("utf-8"))


def upgrade(
    catalog: Catalog,
    migrations: Sequence[Migration],
    layout: ConfigLayout,
    backup_root: Path,
    *,
    records: Sequence[RecordFile] = (),
    dry_run: bool = False,
    now: datetime | None = None,
) -> UpgradeResult:
    """Upgrade every operator file to the catalog's ``config_version``.

    Args:
        catalog: Option catalog.
        migrations: Full migration chain.
        layout: Where operator files live.
        backup_root: Directory receiving ``<timestamp>/`` backups.
        records: Files of records to upgrade with them, all or nothing.
        dry_run: Compute and return the diff without writing.
        now: Backup timestamp, in the zone the name shows, with its offset;
            ``None`` means now, in UTC.

    Returns:
        UpgradeResult: The changes, their diff, and the backup location.

    Raises:
        UpgradeError: If migration or validation fails; nothing is written.
        OSError: If reading or writing fails; written files are rolled back.
    """
    changes = plan_upgrade(catalog, migrations, read_layers(layout), records)
    if dry_run or not changes:
        return UpgradeResult(changes, None, dry_run)
    triples = [(c.path, c.before, c.after) for c in changes]
    return UpgradeResult(changes, commit(layout.config_dir, triples, backup_root, now), False)
