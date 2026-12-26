"""``vakr interface order``: set the number that orders interfaces of a device (E.49 #16).

``order DEVICE IFNAME=N...`` gives interfaces of one device a number from 0 to
1,000,000, and ``IFNAME=`` clears it, all or nothing (E.49 #12). A lower number
comes first inside the interface's tier, after sticky and WAN circuits (E.42
#4). It writes through the same service as the web UI and the API
(``vakr.inventory.edits.annotation_order``), audited as ``cli:<login>``.
Interfaces that ``inventory.toml`` governs are refused, naming the file; on a
peer every change is refused, naming the primary (MPOS-003).

Exit status: 0 success; 1 refused or invalid; 2 a malformed IFNAME=N; 4 the
metadata database is unavailable.

Dependencies:
    vakr.inventory.edits.annotation_order: The change.
    vakr.cli.cmd_interface_edit, inventory_support: Lookups, storage, guards.

Safety:
    Changes only ``display_rank``; history and telemetry are untouched.

Example:
    $ sudo vakr interface order edge1.example.net Gi0/0/1=10 Gi0/0/2=20 Gi0/0/3=
    set 3 interfaces, 0 already so
"""

import argparse
from typing import Any

from vakr.adapters.sqlite.metadata import sqlite_uow_factory
from vakr.cli.cmd_interface_edit import interfaces_of
from vakr.cli.inventory_support import EXIT_OK, guarded, local_actor, require_store
from vakr.cli.node_guard import refused_on_peer
from vakr.domain.interest import MAX_DISPLAY_RANK, MIN_DISPLAY_RANK
from vakr.domain.plurals import counted
from vakr.inventory.edits.annotation_order import set_order
from vakr.ports.clock import SystemClock


def register_order(actions: Any) -> None:
    """Add ``order`` to ``vakr interface`` (E.49 #16).

    Args:
        actions: The ``interface`` sub-parser collection.

    Returns:
        None

    Raises:
        None
    """
    order = actions.add_parser("order", help="set the number that orders interfaces (E.49)")
    order.add_argument("device", metavar="DEVICE", help="device name or UUID")
    order.add_argument("numbers", metavar="IFNAME=N", nargs="+", type=number,
                       help=f"a number from {MIN_DISPLAY_RANK} to {MAX_DISPLAY_RANK:,}, lower "
                       "first inside the tier; IFNAME= clears it")  # fmt: skip
    order.set_defaults(func=run_order)


def number(text: str) -> tuple[str, int | None]:
    """Read one ``IFNAME=N`` argument; the name may hold ``=``, the number never does.

    Args:
        text: The argument.

    Returns:
        tuple[str, int | None]: The interface name and its number; ``None`` clears it.

    Raises:
        argparse.ArgumentTypeError: No ``=``, no name, or not a number in range.
    """
    name, equals, value = text.rpartition("=")
    if not equals or not name:
        raise argparse.ArgumentTypeError("write IFNAME=N, or IFNAME= to clear the number")
    if value == "":
        return name, None
    if not value.isascii() or not value.isdigit() or int(value) > MAX_DISPLAY_RANK:
        raise argparse.ArgumentTypeError(
            f"{name}: use a whole number from {MIN_DISPLAY_RANK} to {MAX_DISPLAY_RANK:,}"
        )
    return name, int(value)


@guarded
@refused_on_peer
def run_order(args: argparse.Namespace) -> int:
    """Set or clear the number of interfaces of one device (E.49 #12).

    Args:
        args: ``device`` and ``numbers``.

    Returns:
        int: Exit status.

    Raises:
        DomainError, InventoryError, StorageUnavailableError: Translated by ``guarded``.
    """
    store = require_store()
    try:
        factory = sqlite_uow_factory(store)
        found = interfaces_of(factory, args.device, [name for name, _ in args.numbers])
        pairs = [(i.id, n) for i, (_, n) in zip(found, args.numbers, strict=True)]
        done = set_order(factory, SystemClock(), found[0].device_id, pairs, actor=local_actor())
    finally:
        store.close()
    print(f"set {counted(len(done.changed), 'interface')}, {len(done.unchanged)} already so")
    return EXIT_OK
