"""``vakr setup`` node settings: role, position, the other node, and the collector (MPOS-001, E.90).

``sudo vakr setup --role peer --position west --primary-url https://...``
writes the ``[node]`` settings before anything else, as root, where the
operator files set them, and keeps the files' comments, owner and mode.
``--collector-name`` and ``--collector-id``, as ``vakr collector add`` prints
them, also write ``scheduler.collector_name`` and the identity file, so the
collector starts under the ID that the primary knows. ``--peer-url`` tells a
primary where its peer is; an empty one takes it away.

Without the flags, setup asks for role and position at a terminal when
``config.toml`` exists and sets no ``[node]`` table yet (a first install);
otherwise it changes nothing. The whole configuration is checked before it is
written, so setup never leaves one that the services refuse at start.

Dependencies:
    vakr.config.node_edit: The checked edit, with a backup.
    vakr.app.collector.identity: The identity file.

Safety:
    An identity file with another ID is refused, and then nothing is written: the spool and the
    history of this node belong to that ID. The file is written by the service user, as the
    collector itself writes it. If the configuration can't be written, the file goes again.

Example:
    $ sudo vakr setup --role peer --position west --primary-url https://vakr-east.example.net
"""

import argparse
import sys
from datetime import datetime
from pathlib import Path
from uuid import UUID

import tomlkit
from tomlkit.exceptions import TOMLKitError

from vakr.app.collector.checkpoint import save_checkpoint
from vakr.app.collector.identity import identity_path, identity_record, load_identity
from vakr.cli.times import cli_zone
from vakr.config import project
from vakr.config.node import PEER, PRIMARY
from vakr.config.node_edit import NAME_KEY, NodeEdit, plan_node_edit, write_node_edit
from vakr.domain.ids import CollectorId
from vakr.paths import InstallPaths
from vakr.scheduler.hashing import resolve_collector_name
from vakr.service.user import in_service_child

_FLAGS = {"role": "role", "position": "position", "primary_url": "primary_url",
          "peer_url": "peer_url", NAME_KEY: "collector_name"}  # fmt: skip
"""Each setting, with the flag that gives it."""


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Add the flags of the node and of its collector.

    Args:
        parser: The ``setup`` parser.

    Returns:
        None

    Raises:
        None
    """
    parser.add_argument("--role", choices=(PRIMARY, PEER), help="primary (default) or peer")
    parser.add_argument("--position", help="this node's vantage point, such as east")
    parser.add_argument("--primary-url", help="the primary's https:// address (a peer only)")
    parser.add_argument("--peer-url", help="the peer's https:// address (a primary only); '' "
                        "removes it")  # fmt: skip
    parser.add_argument("--collector-name", metavar="NAME",
                        help="the collector's name, as `vakr collector add` prints it")  # fmt: skip
    parser.add_argument("--collector-id", metavar="ID", type=UUID,
                        help="the collector's ID, as `vakr collector add` prints it")  # fmt: skip


def _ask(question: str, default: str) -> str:
    """Ask one question at the terminal.

    Args:
        question: The prompt.
        default: Answer for an empty line.

    Returns:
        str: The answer.

    Raises:
        EOFError: When input ends.
    """
    answer = input(f"{question} [{default}]: " if default else f"{question}: ").strip()
    return answer or default


def _wanted(args: argparse.Namespace, config_file: Path) -> dict[str, str | None]:
    """Collect the settings to write: the flags, else answers at a first-install terminal.

    Args:
        args: Parsed ``setup`` arguments.
        config_file: ``config.toml``.

    Returns:
        dict[str, str | None]: The settings; ``None`` removes one; empty to change nothing.

    Raises:
        EOFError: When input ends during a question.
        ValueError: If the name is no collector's name, or comes without the ID.
    """
    given = {key: getattr(args, flag) for key, flag in _FLAGS.items() if getattr(args, flag)}
    if args.peer_url == "":
        given["peer_url"] = None
    if (args.collector_name is None) != (args.collector_id is None):
        raise ValueError("--collector-name and --collector-id go together, as `vakr collector add` "
                         "prints them")  # fmt: skip
    if args.collector_name is not None:
        resolve_collector_name(args.collector_name, "")
    if given or not _first_install(config_file) or not (sys.stdin and sys.stdin.isatty()):
        return given
    print("This node's place in a two-position pair (Enter keeps a single node):")
    role = _ask("Role, primary or peer", PRIMARY)
    wanted = {"role": role, "position": _ask("Position label, such as east", "")}
    if role == PEER:
        wanted["primary_url"] = _ask("The primary's https:// address", "")
    return {k: v for k, v in wanted.items() if v}


def _first_install(config_file: Path) -> bool:
    """Tell whether ``config.toml`` is there and sets no ``[node]`` table yet.

    Args:
        config_file: ``config.toml``.

    Returns:
        bool: False without the file.

    Raises:
        ValueError: If it is not TOML.
    """
    if not config_file.exists():
        return False
    try:
        return "node" not in tomlkit.parse(config_file.read_text(encoding="utf-8"))
    except TOMLKitError as exc:
        raise ValueError(f"cannot read {config_file}: {exc}") from None


def apply_node_settings(args: argparse.Namespace, paths: InstallPaths) -> NodeEdit | None:
    """Write the settings asked for and the identity of the collector, both or neither.

    Args:
        args: Parsed ``setup`` arguments.
        paths: The install layout.

    Returns:
        NodeEdit | None: The change, which names no file when all was so already; ``None`` when
        nothing was asked for.

    Raises:
        EOFError: When input ends during a question.
        ValueError: If a setting is not valid, this node has another identity, or a file can't
            be written. Nothing is written then.
    """
    wanted = _wanted(args, paths.config_dir / "config.toml")
    if not wanted:
        return None
    new = _new_identity(args.collector_id, paths)
    edit = plan_node_edit(paths.config_dir, wanted)
    try:
        if new is not None:
            _write_identity(new, args.collector_name, paths)
        now = datetime.now(cli_zone(paths.config_dir))  # the backup's name (ADR-039)
        write_node_edit(paths.config_dir, edit, project.backup_root(paths), now)
    except OSError as exc:
        if new is not None:
            identity_path(paths.state_dir).unlink(missing_ok=True)
        where = exc.filename or paths.config_dir
        raise ValueError(f"cannot write {where}: {exc.strerror}; run `sudo vakr setup`") from None
    return edit


def _new_identity(asked: UUID | None, paths: InstallPaths) -> CollectorId | None:
    """Return the identity to write, if this node does not have it yet.

    Args:
        asked: ``--collector-id``.
        paths: The install layout.

    Returns:
        CollectorId | None: ``None`` when none is asked for, or the file has it.

    Raises:
        ValueError: If the node has another one, or its file can't be read.
    """
    if asked is None:
        return None
    path = identity_path(paths.state_dir)
    try:
        held = load_identity(path)
    except OSError as exc:
        raise ValueError(f"cannot read {path}: {exc.strerror}; run `sudo vakr setup`") from None
    if held is not None and held != asked:
        raise ValueError(
            f"this node's collector is {held}, not {asked}, so nothing was changed. To give this "
            f"node the new one, stop vakr (`sudo systemctl stop vakr.target`), move {path} and "
            f"{paths.state_dir / 'metadata.db'}* out of the way, run `sudo -u vakr vakr db migrate`"
            ", and run this again")  # fmt: skip
    return CollectorId(asked) if held is None else None


def _write_identity(new: CollectorId, name: str, paths: InstallPaths) -> None:
    """Write the identity file as the service user, as the collector does.

    Args:
        new: The collector's ID.
        name: Its name.
        paths: The install layout.

    Returns:
        None

    Raises:
        OSError: If it can't be written.
    """
    path = identity_path(paths.state_dir)

    def write() -> int:
        """Write the file, in the child.

        Args:
            None

        Returns:
            int: 0.

        Raises:
            OSError: If it can't be written.
        """
        save_checkpoint(identity_record(new, name), path)
        return 0

    if in_service_child(write) != 0 or load_identity(path) != new:
        raise OSError(None, "the service user can't write it", str(path))
