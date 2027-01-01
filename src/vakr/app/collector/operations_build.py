"""Building the operation watcher from a collector service's parts (E.32, E.85).

Kept apart from ``CollectorService``, which has no room for it. What may change
while the collector runs is read each time: the settings that a reload
replaces, and the token and the address of the other node.

Dependencies:
    vakr.app.collector: The watcher and its parts.
    vakr.replication: The record of the newest pull.

Safety:
    Opens nothing and sends nothing until a person asks for something.

Example:
    >>> operation_watcher.__name__
    'operation_watcher'
"""

from functools import partial
from typing import Any

from vakr.app.collector.checks import CheckRunner
from vakr.app.collector.observation_loop import take_walk
from vakr.app.collector.operations import OperationWatcher
from vakr.app.collector.own_check import OwnCheck
from vakr.app.collector.partner_work import REQUEST_TIMEOUT_S, PartnerWork, partner_collector
from vakr.app.collector.replication_loop import partner_client
from vakr.app.collector.walk_elsewhere import WalkElsewhere
from vakr.config.node import node_settings
from vakr.domain.ids import CollectorId
from vakr.query.catalog_index import read_collectors
from vakr.replication import observation_status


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
    partner = PartnerWork(partial(partner_client, parts, REQUEST_TIMEOUT_S), clock,
                          lambda: bool(node_settings(parts.config).partner_url))  # fmt: skip
    watcher = OperationWatcher(service.discovery, parts.uow_factory, me, clock)
    watcher.checks = CheckRunner(parts.uow_factory, clock, own, partner, other)
    watcher.elsewhere = WalkElsewhere(parts.uow_factory, me, partner, partial(take_walk, service))
    return watcher
