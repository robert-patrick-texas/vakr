"""Add the collector of a second position, or the token of one built again (MPOS-013, E.90).

vakr has two positions: this node's own collector, and one more. ``CollectorAdder.add`` makes the
record of the second one before its node runs. So its node starts with the ID that the record has,
and polls only what it may: each device of today, and each one added later, gets the start mode.

A collector that is there already, and whose node is lost, gets a new token and nothing else. Its
node starts again under the old ID, and has its choices.

Dependencies:
    vakr.auth.collector_tokens: The token, in the same unit of work.
    vakr.inventory.edits.collector_rules: The refusals.

Safety:
    The record, the choices of every device, the token and the audit events are one change: all or
    nothing. The token is in the answer once, and nowhere else.

Example:
    >>> CollectorAdder.__name__
    'CollectorAdder'
"""

from collections.abc import Callable, Collection
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from vakr.auth.collector_tokens import renew, token_of
from vakr.auth.replication_tokens import (
    IssuedReplicationToken,
    ReplicationTokenService,
    all_tokens,
)
from vakr.domain.catalog import Collector
from vakr.domain.collector_choice import CollectorMode, chosen
from vakr.domain.ids import CollectorId, new_id
from vakr.domain.ownership import API_MANAGED
from vakr.domain.plurals import counted
from vakr.domain.replication import ReplicationToken
from vakr.inventory.collector_list import Reported
from vakr.inventory.edits.collector_rules import (
    CollectorRefusedError,
    require_room,
    require_silent,
)
from vakr.inventory.edits.records import audit
from vakr.inventory.reads import all_devices, expected_collectors
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWork, MetadataUnitOfWorkFactory


@dataclass(frozen=True, slots=True)
class NewCollector:
    """What a person asks for.

    Attributes:
        name: ``scheduler.collector_name`` of its node.
        position: Its position; its name when ``None``.
        starts: What each device gets from it; On when ``None``.
        lifetime: How long its token lives; the default when ``None``.
    """

    name: str
    position: str | None = None
    starts: CollectorMode | None = None
    lifetime: timedelta | None = None


@dataclass(frozen=True, slots=True)
class AddedCollector:
    """A collector whose node can start now.

    Attributes:
        collector: The record.
        own: This node's own collector, whose node the new one answers.
        token: Its token, to show once.
        revoked: The token that it replaces, if one was in force.
        devices: How many devices got a choice; ``None`` for a collector that was there already.
        others: The labels of the other tokens in force; nobody can tell which node uses them.
    """

    collector: Collector
    own: Collector
    token: IssuedReplicationToken
    revoked: ReplicationToken | None
    devices: int | None
    others: tuple[str, ...] = ()


class CollectorAdder:
    """Adds the second collector."""

    def __init__(
        self, metadata: MetadataUnitOfWorkFactory, clock: Clock, reported: Reported,
        own: Callable[[], Collection[CollectorId]], tokens: ReplicationTokenService,
    ) -> None:  # fmt: skip
        """Bind the adder.

        Args:
            metadata: Opens metadata units of work.
            clock: Time source.
            reported: Reads when collectors last reported.
            own: Reads this node's own collector.
            tokens: Makes the token.

        Returns:
            None

        Raises:
            None
        """
        self._metadata, self._clock, self._reported = metadata, clock, reported
        self._own, self._tokens = own, tokens

    def add(self, asked: NewCollector, *, actor: str) -> AddedCollector:
        """Add a collector, or make the token of one whose node is built again.

        Args:
            asked: The collector.
            actor: The administrator.

        Returns:
            AddedCollector: What its node needs.

        Raises:
            CollectorRefusedError: With the reason, and what to do first; nothing is stored.
            ValidationError: If a name, a position or the lifetime is not acceptable.
            StorageError: If the metadata store fails.
        """
        now = self._clock.now_utc()
        with self._metadata() as uow:
            own = self._own_record(uow)
            there = next((c for c in expected_collectors(uow) if c.name == asked.name), None)
            if there is not None and there.id == own.id:
                raise CollectorRefusedError(f"{own.name} is the collector of this node")
            devices = None
            if there is None:
                there, devices = _store(uow, asked, own, now)
                audit(uow, now, actor, "collector.add", ("collector", there.id),
                      f"{there.name} at {there.position}, starts {there.starts.value}; "
                      f"{counted(devices, 'device')} changed", None)  # fmt: skip
            elif asked.position or asked.starts:
                raise CollectorRefusedError(
                    f"{there.name} is there already, and keeps its position and its choices; leave "
                    "out --position and --start")  # fmt: skip
            elif (held := token_of(uow, there.name)) is not None and held.is_live(now):
                require_silent(there, self._reported, now)  # else nobody loses a token
            token, old = renew(uow, self._tokens, there.name, actor=actor, now=now,
                               lifetime=asked.lifetime)  # fmt: skip
            others = tuple(t.label for t in all_tokens(uow)
                           if t.is_live(now) and t.id != token.record.id)  # fmt: skip
            uow.commit()
        return AddedCollector(there, own, token, old, devices, others)

    def _own_record(self, uow: MetadataUnitOfWork) -> Collector:
        """Return this node's own collector.

        Args:
            uow: The open unit of work.

        Returns:
            Collector: The record.

        Raises:
            CollectorRefusedError: Before it first ran: then nobody can tell which one it is.
        """
        found = [c for i in self._own() if (c := uow.collectors.get(i)) is not None]
        if not found:
            raise CollectorRefusedError("this node's own collector has not run yet; first run "
                                        "`sudo systemctl enable --now vakr-collector`")  # fmt: skip
        return found[0]


def _store(
    uow: MetadataUnitOfWork, asked: NewCollector, own: Collector, now: datetime
) -> tuple[Collector, int]:  # fmt: skip
    """Store a new collector, and its start mode in every device.

    Args:
        uow: The open unit of work.
        asked: The collector.
        own: This node's own.
        now: The time (UTC).

    Returns:
        tuple[Collector, int]: The record, and how many devices got a choice.

    Raises:
        CollectorRefusedError: If the second position is taken, or is this node's own.
    """
    position = asked.position or asked.name
    if position.casefold() == own.position.casefold():
        raise CollectorRefusedError(f"the position {own.position} is this node's; give another one "
                                    "with --position")  # fmt: skip
    record = Collector(new_id(CollectorId), asked.name, position, API_MANAGED,
                       starts=asked.starts or CollectorMode.ON)  # fmt: skip
    made = uow.collectors.add(record)  # from here on nobody else writes, so the count is right
    require_room(uow, (own.id,), made.id)
    if made.starts is CollectorMode.ON:
        return made, 0
    devices = all_devices(uow)  # the retired ones too: a person may take one up again
    for d in devices:
        # Its time of change stays, because what this node's collector saw of it is still right.
        choices = chosen(d.collector_choices, made.id, made.starts, now)
        uow.devices.update(replace(d, collector_choices=choices), writer=d.managed_by)
    return made, len(devices)
