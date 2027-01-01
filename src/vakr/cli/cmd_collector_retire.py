"""``vakr collector list``, ``start``, ``retire`` and ``restore`` (MPOS-012, MPOS-013, E.89, E.90).

``list`` shows every collector: its position, what it does now, how many devices it polls On, Ping
only and Off, what a new device gets, and its ID. ``start`` sets what a new device gets. ``retire``
takes a collector that is gone for good out of every list. Its history stays, and its name is free
for the node that is built in its place. ``restore`` brings it back with its name and its choices.

A refusal says why, and what to do first. Each change is audited with the invoking OS user. On a
peer the changes are refused, naming the primary (MPOS-003).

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
from vakr.inventory.edits.collector_rules import CollectorChange

_MODES = {CollectorMode.ON: "On", CollectorMode.PING: "Ping only", CollectorMode.OFF: "Off"}
_HEADS = ("NAME", "POSITION", "STATE", "ON", "PING ONLY", "OFF", "NEW DEVICES", "ID")


def add_actions(actions: Any) -> None:
    """Add the four actions to ``vakr collector``, each with ``--json``.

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
    start = actions.add_parser("start", help="set what a device gets that is added later")
    start.set_defaults(func=run_start)
    for action in (gone, back, start):
        action.add_argument("name", metavar="NAME", help="its name, position or ID")
    start.add_argument("mode", choices=[m.value for m in CollectorMode],
                       help="on (ping and SNMP), ping (no SNMP), or off (nothing)")  # fmt: skip
    for action in (shown, gone, back, start):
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
    with collector_editor(change=False) as editor:
        rows = editor.rows()
    zone, lines = cli_zone(), []
    for r in rows:
        counts = [str(r.modes.get(m, 0)) if r.modes is not None else "-" for m in CollectorMode]
        name = f"{r.collector.name}{' (this node)' if r.own else ''}"
        new = "-" if r.modes is None else r.collector.starts.value
        lines.append([name, r.collector.position, standing_text(r, zone), *counts, new,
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
        found = named(args.name, editor.collectors(), retired=False)
        done = editor.retire(found.id, version=found.version, actor=local_actor())
    return _say(args, f'retired {found.name}; it is now "{done.collector.name}"', done)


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
        found = named(args.name, editor.collectors(), retired=True)
        done = editor.restore(found.id, version=found.version, actor=local_actor())
    return _say(args, f"restored {done.collector.name}; the choices made for it count again", done)


@guarded
@refused_on_peer
def run_start(args: argparse.Namespace) -> int:
    """Set what a device gets from a collector when it is added later.

    Args:
        args: ``name``, ``mode`` and ``--json``.

    Returns:
        int: Exit status.

    Raises:
        DomainError, StorageUnavailableError: Translated by ``guarded``.
    """
    with collector_editor() as editor:
        found = named(args.name, editor.collectors(), retired=False)
        done = editor.start(found.id, CollectorMode(args.mode), version=found.version,
                            actor=local_actor())  # fmt: skip
    return _say(args, f"a new device gets {_MODES[done.collector.starts]} from {found.name}", done)


def _say(args: argparse.Namespace, line: str, done: CollectorChange) -> int:
    """Print what a change did, and what is left to do.

    Args:
        args: ``--json``.
        line: What it did.
        done: The change.

    Returns:
        int: 0.

    Raises:
        None
    """
    c = done.collector
    emit(args, [line, *(f"  - {note}" for note in done.notes)],
         {"id": str(c.id), "name": c.name, "version": c.version, "starts": c.starts.value,
          "notes": list(done.notes)})  # fmt: skip
    return EXIT_OK
