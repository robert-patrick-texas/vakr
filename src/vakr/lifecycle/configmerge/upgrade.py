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
    documents: Reads and migrates one file in memory.
    rewriting: Migrates its text, comments and order kept.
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
from .documents import Document, read_document
from .fileio import commit, is_inside, read_regular
from .layering import load_config
from .migrations import Migration, MigrationError
from .model import ConfigLayout, Issue, Layer, Origin, read_layers
from .rewriting import rewritten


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
        found = "1 problem" if len(self.issues) == 1 else f"{len(self.issues)} problems"
        super().__init__(f"{found}; operator files unchanged")


@dataclass(frozen=True, slots=True)
class RecordFile:
    """A file of records that shares the options' version and migrations (CFGM-007).

    Attributes:
        path: Where it is, if it exists.
        check: Finds the problems of its content at the current version. It
            gets the whole document, so a message can give the line and the
            key of the original text.
        max_bytes: Most bytes its readers accept.
    """

    path: Path
    check: Callable[[Document], Sequence[Issue]]
    max_bytes: int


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
        left: Files outside the configuration directory that were not
            upgraded: an older file of options, or a file of records, which
            was not opened.
    """

    changes: tuple[FileChange, ...]
    backup: Path | None
    dry_run: bool
    left: tuple[Path, ...] = ()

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
    catalog: Catalog, migrations: Sequence[Migration], layers: Sequence[Layer]
) -> tuple[FileChange, ...]:
    """Compute the migrated content of every out-of-date file of options, without writing.

    Args:
        catalog: Option catalog.
        migrations: Full migration chain.
        layers: Current operator files.

    Returns:
        tuple[FileChange, ...]: One change per file not already at the
        current ``config_version``.

    Raises:
        UpgradeError: If the current files cannot be migrated, or the
            migrated configuration is invalid.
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
    return tuple(changes)


def _migrate(
    catalog: Catalog,
    migrations: Sequence[Migration],
    layer: Layer,
    record: RecordFile | None = None,
) -> FileChange | None:
    """Migrate one file's text and state the current ``config_version``.

    Args:
        catalog: Option catalog.
        migrations: Full migration chain.
        layer: The file.
        record: What a file of records must pass; ``None`` for options.

    Returns:
        FileChange | None: The change, or ``None`` when the file already
        states the current version.

    Raises:
        UpgradeError: If the file cannot be read or migrated, or a file of
            records has problems afterwards.
    """
    current = catalog.config_version
    document = read_document(layer, migrations, current)
    issues = list(document.issues)
    if not issues and document.stated and document.version == current:
        # A current file is not rewritten, so its content is not this upgrade's business.
        return None
    if record and not issues:
        issues += record.check(document)
    if issues:
        raise UpgradeError(issues)
    where = Origin(str(layer.path))
    try:
        after = rewritten(layer.raw.decode("utf-8"), migrations, current).encode("utf-8")
    except MigrationError as exc:
        raise UpgradeError([Issue(where, "", str(exc))]) from exc
    if record and len(after) > record.max_bytes:
        # Longer key names may not make a file that no reader accepts any more.
        why = f"larger than {record.max_bytes} bytes after the upgrade"
        raise UpgradeError([Issue(where, "", why)])
    return FileChange(layer.path, layer.raw, after)


def _migrate_record(
    catalog: Catalog, migrations: Sequence[Migration], record: RecordFile
) -> FileChange | None:
    """Read and migrate one file of records.

    Args:
        catalog: Option catalog.
        migrations: Full migration chain.
        record: The file.

    Returns:
        FileChange | None: The change; ``None`` when the file does not exist
        or is current.

    Raises:
        UpgradeError: If it cannot be read or migrated, or has problems.
    """
    try:
        raw = read_regular(record.path, record.max_bytes)
    except OSError as exc:
        why = f"cannot read: {exc.strerror}"
        raise UpgradeError([Issue(Origin(str(record.path)), "", why)]) from exc
    return None if raw is None else _migrate(catalog, migrations, Layer(record.path, raw), record)


def upgrade(
    catalog: Catalog,
    migrations: Sequence[Migration],
    layout: ConfigLayout,
    backup_root: Path,
    *,
    records: Sequence[RecordFile] = (),
    include_outside: bool = False,
    dry_run: bool = False,
    now: datetime | None = None,
) -> UpgradeResult:
    """Upgrade every operator file to the catalog's ``config_version``.

    A file outside the configuration directory, or a link to one, is left as
    it is: a rollback of the release restores the directory only, and the
    previous release would not read the new file.

    Args:
        catalog: Option catalog.
        migrations: Full migration chain.
        layout: Where operator files live.
        backup_root: Directory receiving ``<timestamp>/`` backups.
        records: Files of records to upgrade with them, all or nothing.
        include_outside: Upgrade files outside the directory too.
        dry_run: Compute and return the diff without writing.
        now: Backup timestamp, in the zone the name shows, with its offset;
            ``None`` means now, in UTC.

    Returns:
        UpgradeResult: The changes, their diff, and the backup location.

    Raises:
        UpgradeError: If migration or validation fails; nothing is written.
        OSError: If reading or writing fails; written files are rolled back.
    """
    planned = plan_upgrade(catalog, migrations, read_layers(layout))
    paths = [*(c.path for c in planned), *(r.path for r in records)]
    left = tuple(p for p in paths if not include_outside and not is_inside(p, layout.config_dir))
    changes = [change for change in planned if change.path not in left]
    for record in records:
        if record.path not in left and (c := _migrate_record(catalog, migrations, record)):
            changes.append(c)
    if dry_run or not changes:
        return UpgradeResult(tuple(changes), None, dry_run, left)
    triples = [(c.path, c.before, c.after) for c in changes]
    backup = commit(layout.config_dir, triples, backup_root, now)
    return UpgradeResult(tuple(changes), backup, False, left)
