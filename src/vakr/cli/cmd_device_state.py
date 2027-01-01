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

from vakr.cli.device_edit_support import add_devices, change_many
from vakr.cli.device_options import STATES
from vakr.cli.inventory_support import guarded
from vakr.cli.node_guard import refused_on_peer
from vakr.domain.enums import AdminState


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
    add_devices(parser)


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
    return change_many(args, args.state, lambda editor, ids, actor: editor.set_state(
        ids, AdminState(args.state), actor=actor))  # fmt: skip
