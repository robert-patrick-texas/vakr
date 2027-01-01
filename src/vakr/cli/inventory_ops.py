"""``vakr inventory rediscover`` and ``vakr inventory operations`` (DISC-003, DISC-010, API-011).

``rediscover DEVICE`` asks the collector to rediscover one device now, by
display name or UUID. It is ``vakr device rediscover`` for one device
(``cmd_device_rediscover``, E.48), and its JSON is one operation. It
answers at once with the operation it queued, or
the one already queued or running for that device, and says so when no
collector has reported lately (the operation then waits; it expires after
an hour). ``--wait`` follows the operation about once a second up to
``--timeout`` (300 s, at most 3600 s) and prints how it ended.
``operations [DEVICE]`` lists recent operations, newest first.

Both run in-process on the metadata database, like ``vakr user``: run as
root, the command first becomes the ``vakr`` user, and the request is
audited with the invoking OS user (SEC-018). The API's ``POST
/api/v1/devices/{uuid}/rediscovery`` calls the same service.

Exit status of ``rediscover``: 0 queued (or, with ``--wait``, succeeded);
1 refused (unknown device, not discovered, full queue) or failed; 2 usage
error; 3 with ``--wait``, no collector reporting, the timeout passed, or
the operation expired; 4 the metadata database is unavailable.

Dependencies:
    vakr.cli.cmd_device_rediscover: The request, its output, and the service.
    vakr.cli.inventory_support, operation_render: Store access and output.

Safety:
    Writes only an operation and its audit record; never SNMP from this process.

Example:
    $ sudo vakr inventory rediscover core1 --wait
    queued manual rediscovery of core1 (operation 0190...)
    core1: succeeded: 24 interfaces, 1 new, 0 renumbered, 0 missing, ...
"""

import argparse
import sys

from vakr.adapters.sqlite.metadata import sqlite_uow_factory
from vakr.cli import cmd_device_rediscover
from vakr.cli.inventory_support import EXIT_INVALID, EXIT_OK, emit, guarded, require_store
from vakr.cli.operation_render import operation_lines, operation_row
from vakr.cli.times import cli_zone
from vakr.domain.paging import MAX_PAGE_LIMIT, PageRequest
from vakr.ports.metadata import OperationFilter
from vakr.query.catalog_index import read_collectors
from vakr.query.detail import find_device


def register_operations(actions: argparse._SubParsersAction) -> None:
    """Add ``rediscover`` and ``operations`` under ``vakr inventory``.

    Args:
        actions: The ``inventory`` sub-parser collection.

    Returns:
        None

    Raises:
        None
    """
    ask = actions.add_parser("rediscover", help="rediscover one device now (asynchronous)")
    cmd_device_rediscover.add_arguments(ask, many=False)
    listing = actions.add_parser("operations", help="list recent admin operations")
    listing.add_argument("device", nargs="?", help="only this device's (name or UUID)")
    listing.add_argument("--limit", type=int, default=20, help="most to list (1-500, default 20)")
    listing.add_argument("--json", action="store_true", help="print JSON instead of text")
    listing.set_defaults(func=run_operations)


@guarded
def run_operations(args: argparse.Namespace) -> int:
    """List recent operations, newest first.

    Args:
        args: ``device``, ``limit``, and ``json``.

    Returns:
        int: Exit status.

    Raises:
        DomainError, Unavailable: Translated by ``guarded``.
    """
    if not 1 <= args.limit <= MAX_PAGE_LIMIT:
        print(f"vakr: --limit must be 1 to {MAX_PAGE_LIMIT}", file=sys.stderr)
        return EXIT_INVALID
    store = require_store()
    try:
        where = OperationFilter()
        if args.device is not None:
            with sqlite_uow_factory(store)() as uow:
                device = find_device(uow, args.device)
            if device is None:
                print(f"vakr: no device {args.device[:64]}", file=sys.stderr)
                return EXIT_INVALID
            where = OperationFilter(device_id=device.id)
        service = cmd_device_rediscover.request_service(store)
        ops = service.page(PageRequest(limit=args.limit), where).items
        with sqlite_uow_factory(store)() as uow:
            names = {o.device_id: d.name for o in ops if (d := uow.devices.get(o.device_id))}
            positions = {c.id: c.position for c in read_collectors(uow)}
    finally:
        store.close()
    rows = [operation_row(o, names.get(o.device_id), positions) for o in ops]
    emit(args, operation_lines(ops, names, cli_zone(), positions), {"operations": rows})
    return EXIT_OK
