"""Side effects of ``vakr node promote`` and ``demote``: the partner, audit, and restarts (E.39).

``cmd_node`` decides with ``vakr.replication.promotion`` and calls these:

- ``partner_clients`` builds the partner client the collector would use:
  the token in ``/etc/vakr/secrets/replication.token`` and the shared
  egress settings (proxy, private CAs, strict TLS), 20 s timeout unless
  the caller names another;
- ``audit_change`` appends the ``node.promote`` or ``node.demote`` audit
  record. The command runs as root (it writes ``/etc/vakr`` and restarts
  units), so the database write runs in a child process that becomes the
  ``vakr`` user first, leaving no root-owned WAL or journal file behind;
- ``start_check_status`` makes the services' start check first, as the
  ``vakr`` user, so a restart never stops a service on a saved mistake
  (E.14 decision 8);
- ``restart_services`` runs ``systemctl try-restart`` on the two units
  that read ``node.role`` at start, ``vakr-collector`` (the metadata pull
  and peer inventory) and ``vakr-api`` (the peer refusal), and nothing else.

Dependencies:
    os, subprocess: The child process and ``systemctl`` (argument list, no shell).
    vakr.auth.audit, vakr.replication.client: The record and the client.

Safety:
    The token stays inside the client; nothing here prints or logs it.

Example:
    >>> UNITS
    ('vakr-collector.service', 'vakr-api.service')
"""

import os
import subprocess
import sys
from collections.abc import Callable
from datetime import datetime
from typing import Any

from vakr.adapters.sqlite.metadata import sqlite_uow_factory
from vakr.auth.audit import record
from vakr.cli.inventory_support import StorageUnavailableError, open_store
from vakr.config.commands import report
from vakr.config.loader import EffectiveConfig
from vakr.config.start_check import start_problem
from vakr.domain.errors import DomainError
from vakr.domain.ids import CollectorId
from vakr.paths import InstallPaths
from vakr.replication.client import TIMEOUT_S, PartnerClient
from vakr.replication.token_file import read_token, token_path
from vakr.service.units import EX_CONFIG, SYSTEMCTL, UNITS
from vakr.service.user import in_service_child

RESTART_TIMEOUT_S = 120


def partner_clients(
    paths: InstallPaths, config: EffectiveConfig, timeout_s: float = TIMEOUT_S,
    caller: CollectorId | None = None,
) -> Callable[[str], PartnerClient]:  # fmt: skip
    """Return a builder of partner clients with this node's token and egress settings.

    Args:
        paths: The installation layout.
        config: The effective configuration.
        timeout_s: Socket timeout of each request; less where a person waits.
        caller: This node's own collector, when it is the collector that asks.

    Returns:
        Callable[[str], PartnerClient]: URL to client; reads the token when called.

    Raises:
        None
    """
    from vakr.cli.cmd_tls import build_egress_settings

    def build(url: str) -> PartnerClient:
        """Build one client.

        Args:
            url: The partner's base URL.

        Returns:
            PartnerClient: The client.

        Raises:
            TokenFileError: If the token file is missing or unsafe.
            OSError, ValueError: If the egress settings cannot be built.
        """
        token = read_token(token_path(paths.secrets_dir))
        return PartnerClient(url, token, build_egress_settings(paths, config), timeout_s,
                             caller)  # fmt: skip

    return build


def as_service_user(work: Callable[[], None]) -> str | None:
    """Run ``work`` as the ``vakr`` user, in a child process when this one is root.

    Args:
        work: The database write.

    Returns:
        str | None: ``None`` when it worked, else why it did not.

    Raises:
        None
    """
    if os.geteuid() != 0 or os.environ.get("VAKR_ROOT"):
        try:
            work()
        except (DomainError, OSError, StorageUnavailableError) as exc:
            return str(exc)
        return None

    def run() -> int:
        """Do the work; an error ends the child with status 1.

        Args:
            None

        Returns:
            int: 0.

        Raises:
            DomainError, OSError, StorageUnavailableError: If the write fails.
        """
        work()
        return 0

    return None if in_service_child(run) == 0 else "the audit record was not written"


def start_check_status() -> int:
    """Make the start check of the services that run, as the ``vakr`` user (E.14 decision 8).

    Only a running service restarts, so only one that runs counts. As the
    ``vakr`` user, the check also finds a file that the services can't read.

    Args:
        None

    Returns:
        int: 0 when they take the files; 78 when one would refuse them, with
        the problems printed; 1 when the check could not run.

    Raises:
        None
    """

    def check() -> int:
        """Check, and print what is wrong.

        Args:
            None

        Returns:
            int: 0 or 78.

        Raises:
            None
        """
        if (found := start_problem(running_only=True)) is None:
            return 0
        report(found[1], found[0])
        return EX_CONFIG

    return in_service_child(check)


def audit_change(action: str, summary: str, at: datetime, actor: str) -> str | None:
    """Append the audit record of a role change to this node's metadata database.

    Args:
        action: ``node.promote`` or ``node.demote``.
        summary: Redacted summary: roles and URLs only.
        at: When (UTC).
        actor: ``cli:<login>``.

    Returns:
        str | None: ``None`` when written, else why not.

    Raises:
        None
    """

    def write() -> None:
        """Open the store and append the record.

        Args:
            None

        Returns:
            None

        Raises:
            DomainError: If the database is unavailable or the write fails.
        """
        store = open_store(required=True)
        if store is None:  # open_store raises instead; kept for the type checker
            return
        try:
            with sqlite_uow_factory(store)() as uow:
                record(uow, action, None, summary, at=at, actor=actor)
                uow.commit()
        finally:
            store.close()

    return as_service_user(write)


def restart_services(run: Callable[..., Any] = subprocess.run) -> str:
    """Restart the units that read ``node.role`` at start, if they run.

    Args:
        run: ``subprocess.run``; tests pass a fake.

    Returns:
        str: What happened, for the operator.

    Raises:
        None
    """
    if os.environ.get("VAKR_ROOT"):
        return "not restarted (VAKR_ROOT is set): restart vakr-collector and vakr-api yourself"
    try:
        done = run([SYSTEMCTL, "try-restart", *UNITS], capture_output=True, text=True,
                   timeout=RESTART_TIMEOUT_S, check=False)  # fmt: skip
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"restart failed ({exc}); run `sudo systemctl restart {' '.join(UNITS)}`"
    if done.returncode != 0:
        why = (done.stderr or "").strip().splitlines()[-1:] or ["no message"]
        return f"restart failed ({why[0]}); run `sudo systemctl restart {' '.join(UNITS)}`"
    return f"restarted {' and '.join(UNITS)} (if they were running)"


def confirm(question: str, yes: bool) -> bool:
    """Ask at a terminal unless ``--yes`` was given; elsewhere go ahead.

    Args:
        question: The question.
        yes: ``--yes``.

    Returns:
        bool: Whether to go ahead.

    Raises:
        None
    """
    if yes or not (sys.stdin and sys.stdin.isatty()):
        return True
    try:
        return input(f"{question} [y/N]: ").strip().lower() in ("y", "yes")
    except EOFError:
        return False
