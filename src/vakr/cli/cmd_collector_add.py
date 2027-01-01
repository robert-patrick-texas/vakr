"""``vakr collector add NAME``: the second position, before its node runs (MPOS-013, E.90).

On the primary it makes the collector's record with its ID and its start mode, and its replication
token, and prints the steps for the new node. So the new node polls only what it may, from its first
minute. For a collector that is there, and whose node is lost, it changes no choice, and prints the
same steps with the old ID and a new token.

A peer refuses it, naming the primary (MPOS-003). It prints a token, so it runs as root, like
``vakr replication token create``.

Exit status: 0 success; 1 refused or invalid (the message says why); 2 usage error; 4 a database
is unavailable.

Dependencies:
    vakr.inventory.edits.collector_add: The change.
    vakr.cli.collector_support: The databases.

Safety:
    The token is printed once, and nothing logs it.

Example:
    $ sudo vakr collector add west --start off
"""

import argparse
from datetime import timedelta
from typing import Any

from vakr.cli.collector_support import collector_adder
from vakr.cli.inventory_support import EXIT_OK, guarded
from vakr.cli.node_guard import refused_on_peer
from vakr.cli.replication_support import lifetime_days
from vakr.cli.times import cli_zone
from vakr.cli.user_support import cli_actor
from vakr.config.loader import EffectiveConfig
from vakr.config.node import TOKEN_FILE, node_problems
from vakr.domain.collector_choice import CollectorMode
from vakr.domain.plurals import counted
from vakr.inventory.edits.collector_add import AddedCollector, NewCollector
from vakr.query.text import shown
from vakr.scheduler.hashing import resolve_collector_name

_DOES = {
    CollectorMode.ON: "It polls every device, and each one added later",
    CollectorMode.PING: "It only pings each device, until you turn it on",
    CollectorMode.OFF: "It is Off for each device, until you turn it on",
}
_SECRET = f"/etc/vakr/secrets/{TOKEN_FILE}"
_ONE_STEP = ("If its node still has its files, do step 2 alone, and step 4 if vakr is stopped "
             "there. Do steps 7 and 8 too if you removed `node.peer_url` here. If it is built "
             "again, do every step, and never start the old node again: both would have one ID."
             )  # fmt: skip
_INSTALL = f"sudo install -D -m 0640 -o root -g vakr /dev/stdin {_SECRET}"
"""``-D``: without it uutils ``install`` fails on a token from a pipe where a file is there."""


def add_action(actions: Any) -> None:
    """Add ``add`` to ``vakr collector``.

    Args:
        actions: The sub-parsers of ``collector``.

    Returns:
        None

    Raises:
        None
    """
    add = actions.add_parser("add", help="add the collector of a second node, and print its steps")
    add.add_argument("name", metavar="NAME", help="its name, such as west")
    add.add_argument("--position", help="its position; the name when left out")
    add.add_argument("--start", choices=[m.value for m in CollectorMode],
                     help="what each device gets from it: on (default), ping, or off")  # fmt: skip
    add.add_argument("--lifetime", metavar="DAYS", help="of its token: 1d to 730d (default 365d)")
    add.set_defaults(func=run_add)


@guarded
@refused_on_peer
def run_add(args: argparse.Namespace) -> int:
    """Add the collector, and print its token and the steps.

    Args:
        args: ``name``, ``position``, ``start`` and ``lifetime``.

    Returns:
        int: Exit status.

    Raises:
        DomainError, ValueError, StorageUnavailableError: Translated by ``guarded``.
    """
    name = resolve_collector_name(args.name, "")
    at = args.position or name
    if problems := node_problems(EffectiveConfig({"node": {"position": at}})):
        raise ValueError(f"{problems[0].replace('node.position', 'the position')} (--position)")
    days = lifetime_days(args.lifetime)
    asked = NewCollector(name, args.position, CollectorMode(args.start) if args.start else None,
                         None if days is None else timedelta(days=days))  # fmt: skip
    with collector_adder() as adder:
        added = adder.add(asked, actor=cli_actor())
    print("\n".join([*_what_happened(added), *_left(added), *steps(added)]))
    return EXIT_OK


def _what_happened(added: AddedCollector) -> list[str]:
    """Say what was stored, and show the token.

    Args:
        added: The collector.

    Returns:
        list[str]: The lines.

    Raises:
        None
    """
    c, zone = added.collector, cli_zone()
    if added.devices is None:
        lines = [f"{c.name} is there already (ID {c.id}). Its choices stay as they are."]
    else:
        lines = [f"Added the collector {c.name} at {c.position} (ID {c.id}).",
                 f"{_DOES[c.starts]}."]  # fmt: skip
        if added.devices:
            lines.append(f"{counted(added.devices, 'device')} changed.")
    if added.revoked is not None:
        lines.append(f"Its older replication token {added.revoked.label}, made "
                     f"{shown(added.revoked.created_at, zone)}, is revoked.")  # fmt: skip
    expires = shown(added.token.record.expires_at, zone)
    return [*lines, "", f"Its replication token, which expires {expires}, is shown once:", "",
            f"    {added.token.token.reveal()}", ""]  # fmt: skip


def _left(added: AddedCollector) -> list[str]:
    """Say what a person must know of a collector that was there already.

    Args:
        added: The collector.

    Returns:
        list[str]: The lines; empty for a new collector.

    Raises:
        None
    """
    if added.devices is not None:
        return []
    found = []
    if added.others:
        found = [f"Other tokens are in force: {', '.join(added.others)}. If the lost node used "
                 "one, revoke it: `sudo vakr replication token revoke LABEL`.", ""]  # fmt: skip
    return [*found, _ONE_STEP, ""]


def steps(added: AddedCollector) -> list[str]:
    """Return the steps that bring the new node up, and the way back.

    Args:
        added: The collector.

    Returns:
        list[str]: The lines; the two addresses are words to fill in.

    Raises:
        None
    """
    c, own = added.collector, added.own
    return [
        f"On the node of {c.name}, with vakr installed and not started yet:",
        f"  1. sudo vakr setup --role peer --position {c.position} --primary-url https://PRIMARY "
        f"--collector-name {c.name} --collector-id {c.id}",
        f"  2. {_INSTALL}",
        "     Paste the token, press Enter, then Ctrl-D.",
        "  3. sudo vakr config edit credentials.toml",
        "     Give it the SNMP credentials that the devices name. Copy policies.toml and the",
        "     keywords of [interface_classification] from this node too.",
        "  4. sudo systemctl enable --now vakr.target vakr-collector vakr-api",
        f"So that this node gets the observations of {c.name}, give its web UI a proxy and a "
        "certificate, as this one has. Then:",
        f"  5. There: sudo vakr replication token create {own.name}",
        f"  6. Here: {_INSTALL}",
        "     Paste that token, press Enter, then Ctrl-D.",
        "  7. Here: sudo vakr setup --peer-url https://PEER",
        "  8. Here: sudo systemctl restart vakr.target",
        "PRIMARY and PEER are the addresses of the two web UIs; each node must reach the other one "
        "on port 443. With a CA of your own, trust it on both nodes first: `sudo vakr tls trust-ca "
        "FILE`.",
        "Look with `sudo vakr collector list`. See docs/operations/two-positions.md.",
    ]
