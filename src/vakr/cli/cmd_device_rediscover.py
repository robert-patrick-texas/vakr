"""``vakr device rediscover DEVICE...``: discover 1 to 500 devices now (DISC-003, DISC-010, E.48).

The command line's side of **Discover now**, through the same service as the
device list and ``POST /api/v1/devices/rediscovery``
(``OperationService.request_many``): all or none. When any device is unknown
or no collector would discover it, nothing is queued and each refused device
is printed with its reason. A device that already has a rediscovery queued
or running is followed, not queued again. ``vakr inventory rediscover
DEVICE`` is the same command for one device, with its JSON shape of one
operation; ``vakr device rediscover --json`` prints ``{"operations": [...]}``.

``--wait`` follows every operation about once a second up to ``--timeout``
(300 s, at most 3600 s) and prints how each ended. ``--cancel`` takes back
each device's queued rediscovery instead (``rediscover_cancel``, E.49). The
request is audited once, with the invoking OS user (SEC-018). On a peer it
is refused (MPOS-003).

Exit status: 0 queued (or, with ``--wait``, every one succeeded); 1 refused
(unknown device, not discovered, full queue) or any failed; 2 usage error;
3 with ``--wait``, no collector reporting, the timeout passed, or any expired
or was cancelled;
4 the metadata database is unavailable.

Dependencies:
    vakr.operations: The request and read service.
    vakr.cli.inventory_support, user_support, status_stores: Store access, actor, configuration.
    vakr.cli.operation_follow: The messages, and ``--wait``.

Safety:
    Writes only operations and one audit record; never SNMP from this process.
    Prints names as stored; an unknown name is cut to 64 characters.

Example:
    $ sudo vakr device rediscover edge1.example.net edge2.example.net
    queued manual rediscovery of edge1.example.net (operation 0190...)
    queued manual rediscovery of edge2.example.net (operation 0190...)
"""

import argparse
import sys
from collections.abc import Callable

from vakr.adapters.sqlite.metadata import SqliteMetadataStore, sqlite_uow_factory
from vakr.cli.inventory_support import EXIT_INVALID, guarded, require_store
from vakr.cli.node_guard import refused_on_peer
from vakr.cli.operation_follow import add_timeout, announce, follow
from vakr.cli.rediscover_cancel import run_cancel
from vakr.cli.status_stores import load_config
from vakr.cli.user_support import cli_actor
from vakr.domain.inventory import Device
from vakr.domain.plurals import counted
from vakr.operations import OperationService, limits, operation_service, refusal
from vakr.paths import InstallPaths
from vakr.ports.clock import SystemClock
from vakr.query.catalog_index import read_collectors
from vakr.query.detail import find_device

COMMAND = "vakr device rediscover"


def add_arguments(parser: argparse.ArgumentParser, *, many: bool) -> None:
    """Add the devices, ``--wait``, ``--timeout`` and the handler.

    Args:
        parser: ``device rediscover`` (many devices) or ``inventory rediscover`` (one).
        many: Take 1 to 500 devices and print JSON as a list.

    Returns:
        None

    Raises:
        None
    """
    if many:
        parser.add_argument("devices", nargs="+", metavar="DEVICE",
                            help=f"display name or UUID; 1 to {limits.MAX_BATCH}")  # fmt: skip
    else:
        parser.add_argument("devices", nargs=1, metavar="device", help="display name or UUID")
    how = parser.add_mutually_exclusive_group()
    how.add_argument("--wait", action="store_true", help="follow it until it ends")
    if many:
        how.add_argument("--cancel", action="store_true",
                         help="cancel each device's queued rediscovery instead (E.49)")  # fmt: skip
    add_timeout(parser, "how long --wait follows it")
    parser.add_argument("--json", action="store_true", help="print JSON instead of text")
    parser.set_defaults(func=run_rediscover, many=many)


def request_service(store: SqliteMetadataStore) -> OperationService:
    """Build the request service with the configured default reachability strategy.

    Args:
        store: The metadata store.

    Returns:
        OperationService: The service.

    Raises:
        None
    """
    config = load_config(InstallPaths.from_environment(), COMMAND)
    return operation_service(sqlite_uow_factory(store), SystemClock(), config)


def print_refused(
    found: list[tuple[str, Device | None]], why_not: Callable[[Device], str | None]
) -> bool:
    """Print why each named device may not have the operation, if any may not (E.48).

    Args:
        found: Each name as typed, with its device or ``None``.
        why_not: Gives the reason of a device that exists, or ``None``.

    Returns:
        bool: True when any is refused, so nothing may be queued.

    Raises:
        None
    """
    why = [f"no device {text[:64]}" if d is None else why_not(d) for text, d in found]
    refused = list(dict.fromkeys(w for w in why if w is not None))
    if refused:
        print(f"vakr: nothing queued; {counted(len(refused), 'device')} refused:", file=sys.stderr)
        print("\n".join(f"  {w}" for w in refused), file=sys.stderr)
    return bool(refused)


@guarded
@refused_on_peer
def run_rediscover(args: argparse.Namespace) -> int:
    """Queue a manual rediscovery of every named device and, with ``--wait``, follow them.

    Args:
        args: ``devices``, ``many``, ``wait``, ``timeout``, and ``json``.

    Returns:
        int: Exit status.

    Raises:
        DomainError, Unavailable: Translated by ``guarded``.
    """
    if len(args.devices) > limits.MAX_BATCH:
        print(f"vakr: name 1 to {limits.MAX_BATCH} devices", file=sys.stderr)
        return EXIT_INVALID
    if getattr(args, "cancel", False):
        return run_cancel(args)
    store = require_store()
    try:
        with sqlite_uow_factory(store)() as uow:
            found = [(text, find_device(uow, text)) for text in args.devices]
            # As queue_batch does: only a choice can refuse a device for its collectors.
            chosen = any(d and d.collector_choices for _, d in found)
            collectors = read_collectors(uow) if chosen else ()
        service = request_service(store)
        default = service.default_strategy
        if print_refused(found, lambda d: refusal(d, default, collectors)):
            return EXIT_INVALID
        ids = [d.id for _, d in found if d]
        done = service.request_many(ids, actor=cli_actor())
        ops = announce(args, done, ids, "manual rediscovery")
        return follow(args, service, ops, COMMAND, wait=args.wait)
    finally:
        store.close()
