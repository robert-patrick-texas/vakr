"""``vakr device rediscover --cancel DEVICE...``: take back queued rediscoveries (DISC-003, E.49).

For each named device, the command cancels its rediscovery that no collector
has claimed yet, with the same write as the device page and ``POST
/api/v1/operations/{uuid}/cancel`` (``operations.cancel``). Stale ones are
given up once first, as every request does (E.48 #16). Each
cancel is its own write and its own audit event, with the invoking OS user
(SEC-018). A device whose rediscovery runs is named and left alone: a running
discovery is never stopped. So is a device with none queued. An unknown name
stops the command before anything is cancelled. On a peer it is refused
(MPOS-003), as ``vakr device rediscover`` is.

Exit status: 0 every device's rediscovery was cancelled; 1 an unknown device,
or any device with none queued or one running; 2 usage error; 4 the metadata
database is unavailable.

Dependencies:
    vakr.operations: The expiry and the cancel.
    vakr.cli.inventory_support, user_support, operation_render: Store access, actor, output.
    vakr.query.detail: Finding a device by name or UUID.

Safety:
    Writes only operations and audit records; never SNMP from this process.
    Prints names as stored; an unknown name is cut to 64 characters.

Example:
    $ sudo vakr device rediscover --cancel edge1.example.net
    cancelled the manual rediscovery of edge1.example.net (operation 0190...)
"""

import argparse
import sys

from vakr.adapters.sqlite.metadata import sqlite_uow_factory
from vakr.cli.inventory_support import EXIT_INVALID, EXIT_OK, emit, require_store
from vakr.cli.operation_render import operation_row
from vakr.cli.user_support import cli_actor
from vakr.domain.operations import Operation, OperationKind
from vakr.operations import NotQueuedError, OperationService
from vakr.operations.cancel import cancel_queued
from vakr.ports.clock import SystemClock
from vakr.query.detail import find_device


def run_cancel(args: argparse.Namespace) -> int:
    """Cancel the queued rediscovery of every named device.

    Args:
        args: ``devices`` and ``json``.

    Returns:
        int: Exit status, as the module docstring says.

    Raises:
        DomainError, Unavailable: Translated by the caller's ``guarded``.
    """
    store = require_store()
    try:
        factory, clock, actor = sqlite_uow_factory(store), SystemClock(), cli_actor()
        OperationService(factory, clock).expire_stale()  # once, as each request does first
        with factory() as uow:
            found = [(text, find_device(uow, text)) for text in dict.fromkeys(args.devices)]
            if unknown := [text[:64] for text, d in found if d is None]:
                print(f"vakr: nothing cancelled; no device {', '.join(unknown)}", file=sys.stderr)
                return EXIT_INVALID
            active = [(d.name, uow.operations.active_for_device(d.id, OperationKind.REDISCOVERY))
                      for _, d in found if d is not None]  # fmt: skip
        done: list[tuple[Operation, str]] = []
        code = EXIT_OK
        for name, op in active:
            if op is None:
                print(f"vakr: {name} has no rediscovery queued", file=sys.stderr)
                code = EXIT_INVALID
                continue
            try:
                done.append((cancel_queued(factory, clock, op.id, actor, None), name))
            except NotQueuedError as exc:
                print(f"vakr: {name}: {exc}", file=sys.stderr)
                code = EXIT_INVALID
        _show(args, done)
        return code
    finally:
        store.close()


def _show(args: argparse.Namespace, done: list[tuple[Operation, str]]) -> None:
    """Print each cancelled operation, as text or as JSON.

    Args:
        args: ``json``.
        done: The cancelled operations with their devices' names.

    Returns:
        None

    Raises:
        None
    """
    if args.json:
        emit(args, [], {"operations": [operation_row(op, name) for op, name in done]})
        return
    for op, name in done:
        print(f"cancelled the manual rediscovery of {name} (operation {op.id})")
