"""Name the operator who runs a command, for audit records (SEC-018).

Each command that changes something records who ran it: ``cli:<login name>``,
or ``cli:<person> (sudo)`` when a person ran it with sudo, so an audit
record names the person and not root. ``vakr db migrate`` reads the name
before it becomes the services' user, so this module imports nothing of
vakr: the name costs no load of the auth package.

Dependencies:
    getpass, os: The login name and ``SUDO_USER``.

Safety:
    The names come from the environment, so each is cut to 64 printable
    characters; ``SUDO_USER`` keeps letters, digits and ``._-`` only.

Example:
    >>> cli_actor().startswith("cli:")
    True
"""

import getpass
import os


def local_actor() -> str:
    """Name the operator running the command, for audit records (SEC-018).

    Args:
        None

    Returns:
        str: ``cli:<login name>``, or ``cli:unknown``.

    Raises:
        None
    """
    try:
        name = getpass.getuser().strip()
    except OSError:
        name = ""
    clean = "".join(c for c in name if c.isprintable() and not c.isspace())[:64]
    return f"cli:{clean or 'unknown'}"


def cli_actor() -> str:
    """Name the operator for audit records, seeing through ``sudo`` (SEC-018).

    Args:
        None

    Returns:
        str: ``cli:<sudo user> (sudo)`` under sudo, else ``cli:<login name>``.

    Raises:
        None
    """
    actor = local_actor()
    invoker = "".join(c for c in os.environ.get("SUDO_USER", "") if c.isalnum() or c in "._-")
    if actor == "cli:root" and invoker and invoker != "root":
        return f"cli:{invoker[:64]} (sudo)"
    return actor
