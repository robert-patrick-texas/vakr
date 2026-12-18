"""``vakr device state STATE DEVICE...``: set vakr's own state of one or more devices (E.44).

The command line's side of the device list's "Set state", through the same
bulk editor (``vakr.inventory.edits.device_bulk``): Active (``enabled``),
Maintenance, Ping or Disabled, for 1 to 500 devices of any source in one
change (ADR-040: a stricter state of the source still counts), all or
nothing, with the checks of an edit and one audit event for each device
that changes (``cli:<login>``). Ping polls a device with ICMP alone: SNMP
polling and discovery stop. ``vakr device remove`` retires a device.

Exit status: 0 success; 1 refused or invalid (the message says why); 2
usage error; 4 the metadata database is unavailable.

Dependencies:
    vakr.inventory.edits.device_bulk: The editor.
    vakr.cli.inventory_support, device_edit_support: Storage, options, output.
    vakr.domain.source: ``SETTABLE``, the states a person sets.

Safety:
    Prints device names and UUIDs only.

Example:
    $ sudo vakr device state ping edge1.example.net edge2.example.net
    ping: 2 changed, 0 had it already
"""

import argparse
import json
import sys

from vakr.adapters.sqlite.metadata import sqlite_uow_factory
from vakr.cli.device_edit_support import edit_checks, edit_upstream
from vakr.cli.inventory_support import EXIT_INVALID, EXIT_OK, guarded, local_actor, require_store
from vakr.cli.node_guard import refused_on_peer
from vakr.domain.enums import AdminState
from vakr.domain.source import SETTABLE
from vakr.inventory.edits.device_bulk import MAX_BULK_DEVICES, BulkOutcome, DeviceBulkEditor
from vakr.inventory.edits.records import find_device
from vakr.ports.clock import SystemClock

STATES = tuple(s.value for s in SETTABLE)
"""The states a person sets; ``enabled`` is Active (E.44 #6)."""


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Add the state and the devices.

    Args:
        parser: The ``state`` subcommand.

    Returns:
        None

    Raises:
        None
    """
    parser.add_argument("state", choices=STATES, help="enabled (Active), maintenance, "
                        "ping (ICMP only), or disabled")  # fmt: skip
    parser.add_argument("devices", nargs="+", metavar="DEVICE",
                        help=f"device name or UUID; 1 to {MAX_BULK_DEVICES}")  # fmt: skip


@guarded
@refused_on_peer
def run_state(args: argparse.Namespace) -> int:
    """Find every named device, then set their state in one change.

    Args:
        args: ``state``, ``devices``, ``--json`` and ``--config-dir``.

    Returns:
        int: Exit status.

    Raises:
        InventoryError, DomainError, StorageUnavailableError: Translated by ``guarded``.
    """
    checks, upstream = edit_checks(args), edit_upstream(args)
    store = require_store()
    try:
        factory = sqlite_uow_factory(store)
        with factory() as uow:
            found = [(name, find_device(uow, name)) for name in args.devices]
        ids = [device.id for _, device in found if device is not None]
        if missing := [name for name, device in found if device is None]:
            print(f"vakr: no device named {missing[0]!r}; nothing changed", file=sys.stderr)
            return EXIT_INVALID
        editor = DeviceBulkEditor(factory, SystemClock(), lambda: checks, upstream)
        done = editor.set_state(ids, AdminState(args.state), actor=local_actor())
    finally:
        store.close()
    _print(args, done)
    return EXIT_OK


def _print(args: argparse.Namespace, done: BulkOutcome) -> None:
    """Print what changed, as text or as the API's ``BulkOut`` JSON.

    Args:
        args: ``state`` and ``--json``.
        done: The outcome.

    Returns:
        None

    Raises:
        None
    """
    if args.json:
        print(json.dumps({"changed": [str(i) for i in done.changed],
                          "unchanged": [str(i) for i in done.unchanged]}))  # fmt: skip
        return
    print(f"{args.state}: {len(done.changed)} changed, {len(done.unchanged)} had it already")
