"""``vakr collector list``, ``retire NAME`` and ``restore NAME`` (MPOS-012, E.89, ADR-042).

``list`` shows every collector: its position, what it does now, how many devices it polls On, Ping
only and Off, and its ID. ``retire`` takes a collector that is gone for good out of every list. Its
history stays, and its name is free for the node that is built in its place. ``restore`` brings it
back with its name and its choices.

A refusal says why, and what to do first. Each change is audited with the invoking OS user. On a
peer both are refused, naming the primary (MPOS-003).

Exit status: 0 success; 1 refused (the message says why); 2 usage error; 4 a database is
unavailable.

Dependencies:
    vakr.cli.collector_support: The databases, the finder and the words.
    vakr.inventory.edits.collectors: The rules.

Safety:
    Prints names, positions, IDs and times only.

Example:
    $ sudo vakr collector retire west
    retired west; it is now "west (retired 2027-01-01)"
"""

import argparse
from typing import Any

from vakr.cli.collector_support import collector_editor, named, row_json, standing_text
from vakr.cli.inventory_support import EXIT_OK, emit, guarded, local_actor
from vakr.cli.node_guard import refused_on_peer
from vakr.cli.status_render import table
from vakr.cli.times import cli_zone
from vakr.domain.collector_choice import CollectorMode

_HEADS = ("NAME", "POSITION", "STATE", "ON", "PING ONLY", "OFF", "ID")


def add_actions(actions: Any) -> None:
    """Add the three actions to ``vakr collector``, each with ``--json``.

    Args:
        actions: The sub-parsers of ``collector``.

    Returns:
        None

    Raises:
        None
    """
    shown = actions.add_parser("list", help="list the collectors, the retired ones too")
    shown.set_defaults(func=run_list)
    gone = actions.add_parser("retire", help="retire a collector that is gone for good")
    gone.set_defaults(func=run_retire)
    back = actions.add_parser("restore", help="bring a retired collector back")
    back.set_defaults(func=run_restore)
    for action in (gone, back):
        action.add_argument("name", metavar="NAME", help="its name, position or ID")
    for action in (shown, gone, back):
        action.add_argument("--json", action="store_true", help="print JSON")


@guarded
def run_list(args: argparse.Namespace) -> int:
    """Print every collector.

    Args:
        args: ``--json``.

    Returns:
        int: Exit status.

    Raises:
        DomainError, StorageUnavailableError: Translated by ``guarded``.
    """
    with collector_editor() as editor:
        rows = editor.rows()
    zone, lines = cli_zone(), []
    for r in rows:
        counts = [str(r.modes.get(m, 0)) if r.modes is not None else "-" for m in CollectorMode]
        name = f"{r.collector.name}{' (this node)' if r.own else ''}"
        lines.append([name, r.collector.position, standing_text(r, zone), *counts,
                      str(r.collector.id)])  # fmt: skip
    emit(args, table(_HEADS, lines, {}) if rows else ["no collectors yet"],
         {"collectors": [row_json(r) for r in rows]})  # fmt: skip
    return EXIT_OK


@guarded
@refused_on_peer
def run_retire(args: argparse.Namespace) -> int:
    """Retire a collector.

    Args:
        args: ``name`` and ``--json``.

    Returns:
        int: Exit status.

    Raises:
        DomainError, StorageUnavailableError: Translated by ``guarded``.
    """
    with collector_editor() as editor:
        found = named(args.name, editor.rows(), retired=False)
        stored = editor.retire(found.id, version=found.version, actor=local_actor())
    emit(args, [f'retired {found.name}; it is now "{stored.name}"'],
         {"id": str(stored.id), "name": stored.name, "version": stored.version})  # fmt: skip
    return EXIT_OK


@guarded
@refused_on_peer
def run_restore(args: argparse.Namespace) -> int:
    """Bring a retired collector back.

    Args:
        args: ``name`` and ``--json``.

    Returns:
        int: Exit status.

    Raises:
        DomainError, StorageUnavailableError: Translated by ``guarded``.
    """
    with collector_editor() as editor:
        found = named(args.name, editor.rows(), retired=True)
        stored = editor.restore(found.id, version=found.version, actor=local_actor())
    emit(args, [f"restored {stored.name}; the choices made for it count again"],
         {"id": str(stored.id), "name": stored.name, "version": stored.version})  # fmt: skip
    return EXIT_OK
