"""Building the operation watcher from a collector service's parts (E.32, E.85).

Kept apart from ``CollectorService``, which has no room for it. What may change
while the collector runs is read each time: the settings that a reload
replaces, and the token and the address of the other node.

Dependencies:
    vakr.app.collector: The watcher and its parts.
    vakr.replication: The client and the record of the newest pull.

Safety:
    Opens nothing and sends nothing until a person asks for something.

Example:
    >>> operation_watcher.__name__
    'operation_watcher'
"""

from typing import Any

from vakr.app.collector.checks import CheckRunner
from vakr.app.collector.operations import OperationWatcher
from vakr.app.collector.own_check import OwnCheck
from vakr.app.collector.partner_work import REQUEST_TIMEOUT_S, PartnerWork, partner_collector
from vakr.app.collector.walk_elsewhere import WalkElsewhere
from vakr.config.node import node_settings
from vakr.domain.ids import CollectorId
from vakr.query.catalog_index import read_collectors
from vakr.replication import observation_status
from vakr.replication.client import PartnerClient
from vakr.replication.token_file import read_token, token_path


def operation_watcher(service: Any) -> OperationWatcher:
    """Build the watcher with its checks and its way to the other node.

    Args:
        service: The collector service, with its discovery and its two steps.

    Returns:
        OperationWatcher: Ready to ``watch``.

    Raises:
        None
    """
    parts, clock = service.parts, service.clock
    me: CollectorId = parts.collector.id

    def connect() -> PartnerClient:
        """Build the client from the files as they are now (blocking).

        Args:
            None

        Returns:
            PartnerClient: With a short timeout: a person waits.

        Raises:
            TokenFileError, OSError, ValueError, EgressError: If a file or a setting is wrong.
        """
        from vakr.cli.cmd_tls import build_egress_settings

        url = node_settings(parts.config).partner_url
        token = read_token(token_path(parts.paths.secrets_dir))
        settings = build_egress_settings(parts.paths, parts.config)
        return PartnerClient(url, token, settings, REQUEST_TIMEOUT_S)

    def other() -> CollectorId | None:
        """Read which collector the other node has (blocking).

        Args:
            None

        Returns:
            CollectorId | None: The collector, or ``None`` before the first pull.

        Raises:
            StorageError: If the metadata store fails.
        """
        heard = observation_status.read_status(parts.paths.state_dir / observation_status.FILE)
        with parts.uow_factory() as uow:
            return partner_collector(heard, read_collectors(uow), me)

    own = OwnCheck(me, parts.prober, parts.snmp_factory, clock,
                   lambda: service.icmp_step.collector.settings,
                   lambda: service.discovery.config or parts.snmp,
                   parts.provider.summary)  # fmt: skip
    partner = PartnerWork(connect, clock, lambda: bool(node_settings(parts.config).partner_url))
    watcher = OperationWatcher(service.discovery, parts.uow_factory, me, clock)
    watcher.checks = CheckRunner(parts.uow_factory, clock, own, partner, other)
    watcher.elsewhere = WalkElsewhere(parts.uow_factory, me, partner)
    return watcher
