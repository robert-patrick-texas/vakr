"""Refuse a database migration while a service would refuse a configuration file (MIG-001, UPD-T07).

After an ``apt install`` whose release refuses a file, the previous release
still runs and needs the old schema. A migration would make its API answer
503 and close the way back, and the new release could not start either. So
``vakr db migrate`` makes the services' start check first (E.14 decision 8).

Dependencies:
    vakr.config.start_check: The check.
    vakr.config.commands: Prints the problems.

Safety:
    Reads files only. ``ANYWAY`` skips the check, so it never blocks a recovery.

Example:
    $ sudo vakr db migrate
    /etc/vakr/inventory.toml:9: ...
    vakr: nothing was migrated: ...
"""

import argparse
import sys

from vakr.config.commands import report
from vakr.config.start_check import start_problem
from vakr.service.units import EX_CONFIG

ANYWAY = "--no-start-check"
REFUSED = (
    "vakr: nothing was migrated: the services of this release would not start with these files, "
    "and a running one of the previous release needs the old schema. Until you correct them, "
    "do not restart vakr. Then run `sudo dpkg-reconfigure vakr`. "
    f"To migrate anyway, add {ANYWAY}."
)


def add_option(parser: argparse.ArgumentParser) -> None:
    """Add the option that skips the check.

    Args:
        parser: The parser of ``vakr db migrate``.

    Returns:
        None

    Raises:
        None
    """
    text = "migrate even if the services refuse a configuration file"
    parser.add_argument(ANYWAY, action="store_true", help=text)


def refusal_status(args: argparse.Namespace) -> int:
    """Make the services' start check, and print what it finds with the way on.

    Args:
        args: Parsed arguments with ``database`` and ``no_start_check``. A
            file given by name is not the one that the services use.

    Returns:
        int: 78 when a service would refuse a file, else 0.

    Raises:
        None
    """
    if args.database or args.no_start_check or (found := start_problem(running_only=True)) is None:
        return 0
    report(found[1], found[0])
    print(REFUSED, file=sys.stderr)
    return EX_CONFIG
