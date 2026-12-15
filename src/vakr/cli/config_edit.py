"""``vakr config edit FILE``: a checked editor for the files in ``/etc/vakr`` (CONF-011).

It works as ``visudo`` does. It opens a copy in the person's editor, checks
the copy when the editor closes, and replaces the file only with content
that the services take at their start. After a refusal it names the problem
and offers to edit again. So a mistake never waits in a file for the next
reboot, where it would stop collection (E.14 decision 9).

Dependencies:
    vakr.config.edit_check: Which file a name means, and its check.
    vakr.cli.editor: The person's editor, and the end of a lost connection.
    vakr.cli.edit_save: The backup, and the write.
    vakr.config.start_check, vakr.health.service_check: What the services take,
        and whether they run.

Safety:
    The copy may hold secrets. It stays in a folder in ``/run``, in memory,
    that only root can open, and goes away with what the editor left beside
    it. ``/run/vakr`` belongs to the service account, so it is not used. No
    secret is printed, and ``credentials.toml`` gets no backup.

Example:
    $ sudo vakr config edit inventory.toml
    saved /etc/vakr/inventory.toml; the old file is in /var/lib/vakr/config-backups/...
"""

import argparse
import os
import sys
import tempfile
from pathlib import Path

from vakr.cli.edit_save import changes, save
from vakr.cli.editor import (
    EditStoppedError,
    ask_again,
    editor_command,
    ended_by_signals,
    run_editor,
)
from vakr.cli.service_user import in_service_child
from vakr.config import commands, project
from vakr.config.edit_check import Kind, OperatorFile, check_content, find_file
from vakr.config.start_check import start_problem
from vakr.health.service_check import ask_systemd, wanted
from vakr.lifecycle.configmerge import LoadResult
from vakr.paths import InstallPaths
from vakr.service.units import EX_CONFIG, UNITS

RESTART = "sudo systemctl restart vakr.target"
NEXT = {
    Kind.INVENTORY: "next: run `sudo vakr inventory plan`, then `sudo vakr inventory apply`",
    Kind.POLICIES: "next: run `sudo systemctl reload vakr-collector` to use the rules",
    Kind.CREDENTIALS: "the collector uses it from the next poll; no restart is needed",
}
"""What a person does after a save while the services run; for options, see ``_options_step``."""


def run_edit(args: argparse.Namespace) -> int:
    """Edit one file in a checked copy.

    Args:
        args: ``file``.

    Returns:
        int: 0 when both services take the files as they are now; 78 when
        one would not, or when the new content was refused; 1 when the
        editor, the write, or the check after it failed; 2 for a file that is
        not vakr's.

    Raises:
        None
    """
    paths = InstallPaths.from_environment()
    if not os.access(paths.config_dir, os.W_OK):
        print(f"vakr: cannot write in {paths.config_dir}; run it with sudo", file=sys.stderr)
        return 1
    try:
        file = _named(args.file, paths)
        step = _edit(file, paths)
    except (EditStoppedError, OSError) as exc:
        print(f"vakr: {exc}", file=sys.stderr)
        return exc.status if isinstance(exc, EditStoppedError) else 1
    everything = argparse.Namespace(config_dir=None)
    status = in_service_child(lambda: commands.validate(everything, every=True))
    if status == EX_CONFIG:
        print("vakr: the services would not start with the files as they are. Correct what is "
              "named above before you restart vakr.", file=sys.stderr)  # fmt: skip
    elif status != 0:
        print("vakr: the check of all files did not finish. Run `sudo vakr config validate` "
              "before you restart vakr.", file=sys.stderr)  # fmt: skip
    elif step and _service_is_down():
        print(f"next: run `{RESTART}`, because a service is down")
        if file.kind is Kind.INVENTORY:
            print(step)
    elif step:
        print(step)
    return status


def _service_is_down() -> bool:
    """Say whether a service that somebody enabled does not run.

    A service that refused a file at its start stays down until a person
    starts it, so after the correction a reload or a wait is not enough.

    Args:
        None

    Returns:
        bool: ``False`` also when systemd does not answer.

    Raises:
        None
    """
    units = ask_systemd(UNITS) or {}
    return any(wanted(unit) and not unit.up for unit in units.values())


def _named(name: str, paths: InstallPaths) -> OperatorFile:
    """Find the file that the person names.

    Args:
        name: The argument.
        paths: Installation layout.

    Returns:
        OperatorFile: The file.

    Raises:
        EditStoppedError: If vakr reads no such file.
        OSError: If an option file cannot be read.
    """
    try:
        return find_file(name, paths)
    except ValueError as exc:
        raise EditStoppedError(2, str(exc)) from None


def _edit(file: OperatorFile, paths: InstallPaths) -> str | None:
    """Edit a copy until it is good, and save it.

    Args:
        file: The file.
        paths: Installation layout.

    Returns:
        str | None: The next step, or ``None`` when there is none.

    Raises:
        EditStoppedError: If nothing was saved.
        OSError: If the file or its copy cannot be read or written.
    """
    command = editor_command(os.environ)
    folder = file.path.resolve().parent
    if not folder.is_dir() and file.kind is not Kind.OPTIONS:  # a drop-in's folder is made
        raise EditStoppedError(1, f"there is no folder {folder}; make it first")
    before = file.path.read_bytes() if file.path.exists() else None
    options, refused = project.inspect(paths.config_dir), start_problem(every=True)
    private = tempfile.TemporaryDirectory(prefix="vakr-edit-", dir=paths.run_dir.parent)
    with ended_by_signals(), private as name:
        copy = Path(name) / file.path.name
        start = _new_content(file.kind) if before is None else before
        copy.write_bytes(start)
        after, unsure = _edited(command, copy, file, paths)
        if after == start:
            print(f"{file.path}: nothing changed, so nothing was saved", flush=True)
            return None
        try:
            kept = save(file, before, after, paths, Path(name))
        except OSError as exc:
            if file.kind is not Kind.CREDENTIALS:
                print(changes(before or b"", after, file.path), end="")
            why = exc.strerror or exc
            raise EditStoppedError(1, f"could not save {file.path}: {why}") from None
    print(f"saved {file.path}; {kept}", flush=True)  # before the problems of other files
    if unsure:
        commands.report(unsure, "may be wrong too; certain once the mistake below is corrected")
    if file.kind is Kind.OPTIONS:
        return _options_step(None if refused else options, project.inspect(paths.config_dir))
    return NEXT[file.kind]


def _new_content(kind: Kind) -> bytes:
    """Return what a file that does not exist yet starts with.

    Args:
        kind: What it holds.

    Returns:
        bytes: The version line, without which it would count as version 1.
        A credentials file has none.

    Raises:
        None
    """
    if kind is Kind.CREDENTIALS:
        return b""
    return f"config_version = {project.catalog().config_version}\n".encode()


def _edited(
    command: list[str], copy: Path, file: OperatorFile, paths: InstallPaths
) -> tuple[bytes, tuple[str, ...]]:
    """Open the copy in the editor until it is good or unchanged.

    Args:
        command: The editor.
        copy: The copy.
        file: The file that it stands for, which the messages name.
        paths: Installation layout.

    Returns:
        tuple[bytes, tuple[str, ...]]: What to save, and the problems that
        nobody can be certain of yet.

    Raises:
        EditStoppedError: If the editor fails, or the person gives up.
        OSError: If the copy cannot be read.
    """
    start = copy.read_bytes()
    while True:
        run_editor(command, copy)
        raw = copy.read_bytes()
        if raw == start:
            return raw, ()
        found = check_content(file, raw, paths)
        if not found.refused:
            return raw, found.unsure
        commands.report(
            found.refused, f"not saved: no service would start with this {file.path.name}"
        )
        if not ask_again():
            raise EditStoppedError(EX_CONFIG, f"gave up; {file.path} was not changed")


def _options_step(before: LoadResult | None, after: LoadResult) -> str | None:
    """Say how the services take the options that changed.

    Args:
        before: The options before the save; ``None`` when a service refused
            them, so that what runs now was started with others.
        after: The options now.

    Returns:
        str | None: The step; ``None`` when no value changed.

    Raises:
        None
    """
    if before is None:
        return f"next: run `{RESTART}` to use the new settings"
    changed = {option.reload for option in project.catalog().options
               if before.values[option.key] != after.values[option.key]}  # fmt: skip
    if "restart" in changed:
        return f"next: run `{RESTART}` to use the new settings"
    if changed:  # vakr-api reads every option at its start only
        return ("next: run `sudo systemctl reload vakr-collector` and "
                "`sudo systemctl try-restart vakr-api` to use the new settings")  # fmt: skip
    return None
