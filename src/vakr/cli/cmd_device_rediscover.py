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
    vakr.cli.inventory_support, user_support, status_stores, operation_render,
    collector_check: Store access, actor, configuration, output, collector freshness.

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
import time

from vakr.adapters.sqlite.metadata import SqliteMetadataStore, sqlite_uow_factory
from vakr.cli.collector_check import collectors_reporting
from vakr.cli.inventory_support import EXIT_INVALID, EXIT_OK, emit, guarded, require_store
from vakr.cli.node_guard import refused_on_peer
from vakr.cli.operation_render import operation_row
from vakr.cli.rediscover_cancel import run_cancel
from vakr.cli.status_stores import load_config
from vakr.cli.user_support import cli_actor
from vakr.domain.enums import ReachabilityStrategy
from vakr.domain.ids import OperationId
from vakr.domain.inventory import Device
from vakr.domain.operations import Operation, OperationState
from vakr.domain.plurals import counted
from vakr.operations import OperationService, limits, operation_service, refusal
from vakr.paths import InstallPaths
from vakr.ports.clock import SystemClock
from vakr.query.detail import find_device
from vakr.query.operation_text import outcome_words

COMMAND = "vakr device rediscover"
EXIT_WAITED_OUT = 3
_DONE = {OperationState.SUCCEEDED: EXIT_OK, OperationState.FAILED: EXIT_INVALID,
         OperationState.EXPIRED: EXIT_WAITED_OUT,
         OperationState.CANCELLED: EXIT_WAITED_OUT}  # fmt: skip
type Named = list[tuple[Operation, str]]
"""Operations with their devices' names, in request order."""


def _timeout(text: str) -> float:
    """Parse ``--timeout`` and enforce its bounds.

    Args:
        text: Seconds, as typed.

    Returns:
        float: Seconds.

    Raises:
        argparse.ArgumentTypeError: If it is not a number from 1 to ``WAIT_MAX_S``.
    """
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number of seconds") from None
    if not 1 <= value <= limits.WAIT_MAX_S:
        raise argparse.ArgumentTypeError(f"timeout must be 1 to {limits.WAIT_MAX_S:g} seconds")
    return value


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
    parser.add_argument("--timeout", type=_timeout, default=limits.WAIT_DEFAULT_S,
                        metavar="SECONDS", help="how long --wait follows it (default 300, "
                        "at most 3600)")  # fmt: skip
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


def _refused(found: list[tuple[str, Device | None]], default: ReachabilityStrategy) -> list[str]:
    """Say why each named device may not be rediscovered (E.48).

    Args:
        found: Each name as typed, with its device or ``None``.
        default: ``polling.reachability_strategy``.

    Returns:
        list[str]: One reason per refused device; empty when every one may be.

    Raises:
        None
    """
    why = [f"no device {text[:64]}" if d is None else refusal(d, default) for text, d in found]
    return list(dict.fromkeys(w for w in why if w is not None))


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
        service = request_service(store)
        if refused := _refused(found, service.default_strategy):
            print(
                f"vakr: nothing queued; {counted(len(refused), 'device')} refused:", file=sys.stderr
            )
            print("\n".join(f"  {why}" for why in refused), file=sys.stderr)
            return EXIT_INVALID
        ids = [d.id for _, d in found if d]
        done = service.request_many(ids, actor=cli_actor())
        new = {op.id for op, _ in done.queued}
        rank = {device_id: n for n, device_id in enumerate(dict.fromkeys(ids))}
        ops = sorted([*done.queued, *done.waiting], key=lambda o: rank[o[0].device_id])
        for op, name in ops if not args.json else ():
            how = "queued" if op.id in new else f"already {op.state.value}; following"
            print(f"{how} manual rediscovery of {name} (operation {op.id})")
        return _after(args, service, ops)
    finally:
        store.close()


def _after(args: argparse.Namespace, service: OperationService, ops: Named) -> int:
    """Warn when no collector reports, then show the operations or follow them.

    Args:
        args: ``many``, ``wait``, ``timeout``, and ``json``.
        service: The request service.
        ops: The operations, in request order.

    Returns:
        int: Exit status.

    Raises:
        StorageError: If the metadata store fails.
    """
    if collectors_reporting(COMMAND) is False:
        hours = limits.PICKUP_LIMIT.total_seconds() / 3600
        print(f"vakr: no collector has reported lately, so nothing will pick this up until "
              f"vakr-collector runs; it expires {hours:g} h after the request "
              "(`systemctl status vakr-collector`)", file=sys.stderr)  # fmt: skip
        if args.wait:
            _show(args, ops, text=True)
            return EXIT_WAITED_OUT
    if not args.wait:
        _show(args, ops, text=False)
        return EXIT_OK
    return _follow(args, service, ops)


def _follow(args: argparse.Namespace, service: OperationService, ops: Named) -> int:
    """Read the operations about once a second until each ends or the timeout passes.

    Args:
        args: ``timeout``, ``many``, and ``json``.
        service: The request service.
        ops: The operations, in request order.

    Returns:
        int: 0 every one succeeded; 1 any failed; 3 any expired, was purged, or timed out.

    Raises:
        StorageError: If the metadata store fails.
    """
    deadline, codes = time.monotonic() + args.timeout, [EXIT_OK]
    last = {op.id: (op, name) for op, name in ops}
    shown: dict[OperationId, OperationState] = {}
    while True:
        pending = [i for i, (op, _) in last.items() if op.state not in _DONE]
        now = service.get_many(pending)
        for i in pending:
            if i in now:
                last[i] = (now[i], last[i][1])
            else:  # purged meanwhile: nothing left to follow
                codes.append(EXIT_WAITED_OUT)
                del last[i]
        for op, name in last.values():
            if shown.get(op.id) is not op.state and not args.json:
                print(f"{name}: {outcome_words(op)}", flush=True)
            shown[op.id] = op.state
        left = [op for op, _ in last.values() if op.state not in _DONE]
        if not left:
            break
        if time.monotonic() >= deadline:
            what = f"still {left[0].state.value}" if len(left) == 1 else f"{len(left)} still active"
            print(f"vakr: {what} after {args.timeout:g} s; it goes on: "
                  "`vakr inventory operations` shows how it ends", file=sys.stderr)  # fmt: skip
            codes.append(EXIT_WAITED_OUT)
            break
        time.sleep(limits.WAIT_POLL_S)
    codes += [_DONE[op.state] for op, _ in last.values() if op.state in _DONE]
    if args.json:
        _show(args, list(last.values()), text=False)
    return max(codes)


def _show(args: argparse.Namespace, ops: Named, *, text: bool) -> None:
    """Print the operations as JSON with ``--json``; in text mode only when asked.

    Args:
        args: ``many`` and ``json``.
        ops: The operations, in request order.
        text: Print each one's state in text mode.

    Returns:
        None

    Raises:
        None
    """
    if args.json:
        rows = [operation_row(op, name) for op, name in ops]
        emit(args, [], {"operations": rows} if args.many else rows[0])
    elif text:
        for op, name in ops:
            print(f"{name}: {outcome_words(op)}")
