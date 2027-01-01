"""``vakr device check DEVICE... [--from COLLECTOR]``: what answers, from where (MPOS-011, E.85).

Asks each collector, or the one that ``--from`` names, for one ping and one
SNMP read of each device, and prints what each one got: the time of the ping,
the time of the SNMP answer, and the name, uptime, description and maker's
number that the device gives, or the reason where there is no answer. It is
the command line's side of **Check now**, through the same service
(``OperationService.request_many``): 1 to 100 devices, all or none.

It works for every device but a retired one, whatever polls it, so it shows
whether a collector could poll a device before somebody turns that on. It
changes nothing. It works on a peer too: a check is no change of the metadata.
It always waits for the answers, about 5 to 15 s, up to ``--timeout``.

Exit status: 0 every collector that was asked got a ping and an SNMP answer;
1 refused, or any part has no answer; 2 usage error; 3 no collector reporting,
the timeout passed, or any check expired; 4 the metadata database is unavailable.

Dependencies:
    vakr.operations: The request and read service.
    vakr.cli.operation_follow, cmd_device_rediscover: What both commands do.
    vakr.domain.collector_finder: A collector by its name or position.

Safety:
    Writes only operations and one audit record; never a ping or SNMP from this
    process. What a device says of itself is printed without control characters.

Example:
    $ sudo vakr device check edge1.example.net --from west
    queued check of edge1.example.net (operation 0190...)
    edge1.example.net: queued
    edge1.example.net: succeeded:
      west: ping 61.0 ms; SNMP 64.0 ms: edge1, up 14 d 6 h, ...
"""

import argparse
import sys

from vakr.adapters.sqlite.metadata import sqlite_uow_factory
from vakr.cli.cmd_device_rediscover import print_refused, request_service
from vakr.cli.inventory_support import EXIT_INVALID, EXIT_OK, guarded, require_store
from vakr.cli.operation_follow import add_timeout, announce, follow
from vakr.cli.user_support import cli_actor
from vakr.domain.collector_finder import find_collector
from vakr.domain.operations import Operation, OperationKind
from vakr.inventory.reads import expected_collectors
from vakr.operations import limits
from vakr.operations.rules import check_refusal
from vakr.query.catalog_index import read_collectors
from vakr.query.detail import find_device

COMMAND = "vakr device check"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Add the devices, ``--from``, ``--timeout``, ``--json`` and the handler.

    Args:
        parser: ``device check``.

    Returns:
        None

    Raises:
        None
    """
    parser.add_argument("devices", nargs="+", metavar="DEVICE",
                        help=f"display name or UUID; 1 to {limits.MAX_CHECK_BATCH}")  # fmt: skip
    parser.add_argument("--from", dest="collector", metavar="COLLECTOR",
                        help="one collector's name or position; every one by default")  # fmt: skip
    add_timeout(parser, "how long to wait for the answers")
    parser.add_argument("--json", action="store_true", help="print JSON instead of text")
    parser.set_defaults(func=run_check, many=True)


@guarded
def run_check(args: argparse.Namespace) -> int:
    """Queue a check of every named device and follow them to their answers.

    Args:
        args: ``devices``, ``collector``, ``timeout``, and ``json``.

    Returns:
        int: Exit status.

    Raises:
        DomainError, Unavailable: Translated by ``guarded``.
    """
    if len(args.devices) > limits.MAX_CHECK_BATCH:
        print(f"vakr: name 1 to {limits.MAX_CHECK_BATCH} devices", file=sys.stderr)
        return EXIT_INVALID
    store = require_store()
    try:
        with sqlite_uow_factory(store)() as uow:
            collectors = read_collectors(uow)
            found = [(text, find_device(uow, text)) for text in args.devices]
            target = None if args.collector is None else find_collector(
                args.collector, expected_collectors(uow)).id  # fmt: skip
        if print_refused(found, check_refusal):
            return EXIT_INVALID
        service, ids = request_service(store), [d.id for _, d in found if d]
        done = service.request_many(ids, actor=cli_actor(), kind=OperationKind.CHECK,
                                    target_id=target)  # fmt: skip
        ops = announce(args, done, ids, "check")
        code = follow(args, service, ops, COMMAND, wait=True,
                      positions={c.id: c.position for c in collectors})  # fmt: skip
        ended = service.get_many([op.id for op, _ in ops]).values()
        return code or (EXIT_OK if all(_answered(op) for op in ended) else EXIT_INVALID)
    finally:
        store.close()


def _answered(op: Operation) -> bool:
    """Tell whether every collector that was asked got a ping and an SNMP answer.

    Args:
        op: A check that succeeded.

    Returns:
        bool: False where any part has a reason instead of a time.

    Raises:
        None
    """
    return all(a.ping is not None and a.ping.error is None
               and a.snmp is not None and a.snmp.error is None for a in op.answer)  # fmt: skip
