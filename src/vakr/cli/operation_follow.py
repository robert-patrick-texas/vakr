"""Queue messages, and following operations to their end, for the command line (E.32, E.48, E.85).

``vakr device rediscover`` and ``vakr device check`` queue operations and then
say the same things in the same way: what was queued, that no collector
reports, where each one is, and how it ended.

Dependencies:
    vakr.operations: The request and read service.
    vakr.cli.collector_check, operation_render, inventory_support: Freshness and output.

Safety:
    Reads operations about once a second and writes nothing. Prints names as stored.

Example:
    >>> EXIT_WAITED_OUT
    3
"""

import argparse
import sys
import time
from collections.abc import Mapping, Sequence

from vakr.cli.collector_check import collectors_reporting
from vakr.cli.inventory_support import EXIT_INVALID, EXIT_OK, emit
from vakr.cli.operation_render import operation_row
from vakr.domain.ids import CollectorId, DeviceId, OperationId
from vakr.domain.operations import Operation, OperationState
from vakr.operations import Batch, OperationService, limits
from vakr.query.operation_text import check_lines, outcome_words
from vakr.query.text import interval_text

EXIT_WAITED_OUT = 3
_DONE = {OperationState.SUCCEEDED: EXIT_OK, OperationState.FAILED: EXIT_INVALID,
         OperationState.EXPIRED: EXIT_WAITED_OUT,
         OperationState.CANCELLED: EXIT_WAITED_OUT}  # fmt: skip
type Named = list[tuple[Operation, str]]
"""Operations with their devices' names, in request order."""
type Positions = Mapping[CollectorId, str]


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


def add_timeout(parser: argparse.ArgumentParser, what: str) -> None:
    """Add ``--timeout``.

    Args:
        parser: The command.
        what: What it limits, for the help.

    Returns:
        None

    Raises:
        None
    """
    parser.add_argument("--timeout", type=_timeout, default=limits.WAIT_DEFAULT_S,
                        metavar="SECONDS",
                        help=f"{what} (default 300, at most 3600)")  # fmt: skip


def announce(args: argparse.Namespace, done: Batch, ids: Sequence[DeviceId], what: str) -> Named:
    """Print what was queued and what waits already.

    Args:
        args: ``json``, which prints nothing here.
        done: What the request did.
        ids: The devices, in request order.
        what: What a person calls the operation.

    Returns:
        Named: Every operation, in request order.

    Raises:
        None
    """
    new = {op.id for op, _ in done.queued}
    rank = {device_id: n for n, device_id in enumerate(dict.fromkeys(ids))}
    ops = sorted([*done.queued, *done.waiting], key=lambda o: rank[o[0].device_id])
    for op, name in ops if not args.json else ():
        how = "queued" if op.id in new else f"already {op.state.value}; following"
        print(f"{how} {what} of {name} (operation {op.id})")
    return ops


def follow(args: argparse.Namespace, service: OperationService, ops: Named, command: str, *,
           wait: bool, positions: Positions | None = None) -> int:  # fmt: skip
    """Warn when no collector reports, then show the operations or follow them.

    Args:
        args: ``many``, ``timeout``, and ``json``.
        service: The request service.
        ops: The operations, in request order.
        command: The command's name, for configuration warnings.
        wait: Follow them until each has ended.
        positions: Each collector's position, for the answers of a check.

    Returns:
        int: Exit status.

    Raises:
        StorageError: If the metadata store fails.
    """
    if collectors_reporting(command) is False:
        late = interval_text(limits.PICKUP[ops[0][0].kind][0].total_seconds())
        print(f"vakr: no collector has reported lately, so nothing will pick this up until "
              f"vakr-collector runs; it expires {late} after the request "
              "(`systemctl status vakr-collector`)", file=sys.stderr)  # fmt: skip
        if wait:
            _show(args, ops, positions, text=True)
            return EXIT_WAITED_OUT
    if not wait:
        _show(args, ops, positions, text=False)
        return EXIT_OK
    return _follow(args, service, ops, positions)


def _follow(
    args: argparse.Namespace, service: OperationService, ops: Named, positions: Positions | None
) -> int:
    """Read the operations about once a second until each ends or the timeout passes.

    Args:
        args: ``timeout``, ``many``, and ``json``.
        service: The request service.
        ops: The operations, in request order.
        positions: Each collector's position, for the answers of a check.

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
                print(f"{name}: {_words(op, positions)}", flush=True)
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
        _show(args, list(last.values()), positions, text=False)
    return max(codes)


def _words(op: Operation, positions: Positions | None) -> str:
    """Say where an operation is, or how it ended: a check with one line for each collector.

    Args:
        op: The operation.
        positions: Each collector's position.

    Returns:
        str: The words.

    Raises:
        None
    """
    lines = check_lines(op, positions or {})
    return "\n  ".join([f"{op.state.value}:", *lines]) if lines else outcome_words(op)


def _show(args: argparse.Namespace, ops: Named, positions: Positions | None, *, text: bool) -> None:
    """Print the operations as JSON with ``--json``; in text mode only when asked.

    Args:
        args: ``many`` and ``json``.
        ops: The operations, in request order.
        positions: Each collector's position, for the answers of a check.
        text: Print each one's state in text mode.

    Returns:
        None

    Raises:
        None
    """
    if args.json:
        rows = [operation_row(op, name, positions) for op, name in ops]
        emit(args, [], {"operations": rows} if args.many else rows[0])
    elif text:
        for op, name in ops:
            print(f"{name}: {_words(op, positions)}")
