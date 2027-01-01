"""``vakr device collector COLLECTOR on|ping|off DEVICE...``: how a collector polls devices.

Some devices answer one collector alone (MPOS-009, ADR-042). This says for
one collector and one or more devices: ``on`` (ping and SNMP), ``ping``
(ping only), or ``off`` (nothing is sent). The other collector's choice
stays. Off at every collector is refused: use ``vakr device state disabled``. A device that
``inventory.toml`` manages is refused, naming the file. All or nothing, with
an audit event for each device that changes. On a peer the change is refused, naming the
primary (MPOS-003).

Dependencies:
    vakr.cli.device_edit_support: The devices, the editor, and the output.

Safety:
    Prints names and UUIDs only.

Example:
    $ sudo vakr device collector west off edge1.example.net edge2.example.net
    west off: 2 changed, 0 had it already
"""

import argparse

from vakr.cli.device_edit_support import add_devices, change_many
from vakr.cli.inventory_support import guarded
from vakr.cli.node_guard import refused_on_peer
from vakr.domain.collector_choice import CollectorMode


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Add the collector, the mode and the devices.

    Args:
        parser: The ``collector`` subcommand.

    Returns:
        None

    Raises:
        None
    """
    parser.add_argument("collector", metavar="COLLECTOR",
                        help="a collector's name or position, such as west")  # fmt: skip
    parser.add_argument("mode", choices=[m.value for m in CollectorMode],
                        help="on (ping and SNMP), ping (no SNMP), or off (nothing)")  # fmt: skip
    add_devices(parser)


@guarded
@refused_on_peer
def run_collector(args: argparse.Namespace) -> int:
    """Find every named device, then set the collector's mode for them in one change.

    Args:
        args: ``collector``, ``mode``, ``devices``, ``--json`` and ``--config-dir``.

    Returns:
        int: Exit status.

    Raises:
        InventoryError, DomainError, StorageUnavailableError: Translated by ``guarded``.
    """
    return change_many(args, f"{args.collector} {args.mode}", lambda editor, ids, actor:
                       editor.set_collector(ids, args.collector, CollectorMode(args.mode),
                                            actor=actor))  # fmt: skip
