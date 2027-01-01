"""Options that the ``vakr device`` subcommands share: one for each field, and how to print.

Dependencies:
    argparse: The parsers.

Safety:
    Builds parsers only.

Example:
    >>> parser = argparse.ArgumentParser()
    >>> add_common(parser)
    >>> parser.parse_args(["--json"]).json
    True
"""

import argparse
from pathlib import Path

from vakr.domain.enums import AddressFamily, ReachabilityStrategy
from vakr.domain.source import SETTABLE

STATES = tuple(s.value for s in SETTABLE)
"""The states a person sets; ``enabled`` is Active (E.44 #6)."""


def add_fields(parser: argparse.ArgumentParser, *, rename: bool) -> None:
    """Add the device field options.

    Args:
        parser: ``add`` or ``set``.
        rename: Whether ``--name`` and ``--address`` are options (``set``).

    Returns:
        None

    Raises:
        None
    """
    if rename:
        parser.add_argument("--name", help="new name")
        parser.add_argument("--address", help="new poll address: IP literal or DNS name")
    parser.add_argument("--site", help="an existing site's name")
    parser.add_argument("--credential", help="SNMP credential name in the credentials file")
    parser.add_argument("--tags", help="comma-separated tags; replaces them")
    parser.add_argument("--groups", help="comma-separated groups; replaces them")
    parser.add_argument("--comment", help="operator comment")
    parser.add_argument("--admin-state", choices=STATES,
                        help="ping: ICMP only; SNMP polling and discovery stop")  # fmt: skip
    parser.add_argument("--interval", help="poll interval override, such as 120s")
    parser.add_argument("--discovery-interval", help="rediscovery interval override, such as 6h")
    parser.add_argument("--reachability", choices=[*(s.value for s in ReachabilityStrategy), ""])
    parser.add_argument("--address-family", choices=[*(f.value for f in AddressFamily), ""])
    add_common(parser)


def add_common(parser: argparse.ArgumentParser) -> None:
    """Add ``--json``, ``--config-dir``, and the hidden ``--dev``.

    Args:
        parser: A subcommand.

    Returns:
        None

    Raises:
        None
    """
    parser.add_argument("--json", action="store_true", help="print JSON instead of text")
    parser.add_argument("--config-dir", default=None, type=Path, help="configuration directory")
    parser.add_argument("--dev", action="store_true", help=argparse.SUPPRESS)
