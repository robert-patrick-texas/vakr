"""Retire a collector that is gone for good, bring it back, and set how one starts (MPOS-012, E.89).

Nothing is deleted: the history of a retired collector stays, under its position. From then on it
has no part in the state, the lists, the checks, the choices or the reports, because no list of
collectors has it (``CollectorFilter``). What a person chose for it stays stored, and counts again
once it is restored.

Three cases are refused, each with the reason and what to do: this node's own collector, one that
still reports (``still_reports``), and one without which a device would have no collector.

Dependencies:
    vakr.domain.collector_retirement: The names.
    vakr.inventory.collector_list, reads, edits.records: The rows, the devices, and the audit event.
    vakr.ports.metadata: The store. The caller says when a collector last reported.

Safety:
    The record is written first and the devices are read after it, in one unit of work that holds
    the write lock: a choice that another person makes meanwhile counts. A refusal commits nothing.

Example:
    >>> NAMED
    10
"""

import shlex
from collections.abc import Callable, Collection, Sequence
from dataclasses import replace
from datetime import UTC, tzinfo

from vakr.auth.collector_tokens import end, forget
from vakr.auth.replication_tokens import all_tokens
from vakr.domain.catalog import Collector
from vakr.domain.collector_choice import CollectorMode
from vakr.domain.collector_retirement import name_before, restored, retired
from vakr.domain.errors import NotFoundError, StorageError
from vakr.domain.ids import CollectorId
from vakr.domain.plurals import counted
from vakr.inventory.collector_list import CollectorRow, Reported, list_collectors
from vakr.inventory.collectors import off_everywhere
from vakr.inventory.edits.collector_rules import (
    AGAIN,
    NAMED,
    STAYS,
    CollectorChange,
    CollectorRefusedError,
    left_to_do,
    names_of,
    require_filed,
    require_room,
    require_silent,
    require_start,
)
from vakr.inventory.edits.records import audit
from vakr.inventory.model import FILE_OWNER, DeviceEntry
from vakr.inventory.reads import all_collectors, all_devices, expected_collectors
from vakr.ports.clock import Clock
from vakr.ports.metadata import MetadataUnitOfWork, MetadataUnitOfWorkFactory


class CollectorEditor:
    """The list of collectors for admins, and the two changes of one."""

    def __init__(
        self, metadata: MetadataUnitOfWorkFactory, clock: Clock, reported: Reported,
        own: Callable[[], Collection[CollectorId]], zone: tzinfo = UTC, peer_url: str = "",
        filed: Callable[[], Sequence[DeviceEntry]] = tuple,
    ) -> None:  # fmt: skip
        """Bind the editor.

        Args:
            metadata: Opens metadata units of work.
            clock: Time source.
            reported: Reads when collectors last reported.
            own: Reads this node's own collector; empty before it first ran.
            zone: The time zone of the day in a retired collector's name.
            peer_url: ``node.peer_url``, which outlives a retired collector.
            filed: Reads the devices of ``inventory.toml`` as the file is now.

        Returns:
            None

        Raises:
            None
        """
        self._metadata, self._clock, self._reported = metadata, clock, reported
        self._own, self._zone, self._peer_url, self._filed = own, zone, peer_url, filed

    def rows(self) -> tuple[CollectorRow, ...]:
        """List every collector, the retired ones last.

        Args:
            None

        Returns:
            tuple[CollectorRow, ...]: By name.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        with self._metadata() as uow:
            collectors, devices = all_collectors(uow), all_devices(uow, include_retired=False)
        try:
            last = self._reported([c.id for c in collectors])
        except StorageError:
            last = None
        return list_collectors(collectors, devices, last, self._own(), self._clock.now_utc())

    def collectors(self) -> tuple[Collector, ...]:
        """Return every collector, the retired ones too, without what each one does.

        Args:
            None

        Returns:
            tuple[Collector, ...]: By name.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        with self._metadata() as uow:
            return all_collectors(uow)

    def retire(self, collector_id: CollectorId, *, version: int, actor: str,
               request_id: str | None = None) -> CollectorChange:  # fmt: skip
        """Retire a collector that is gone for good.

        Args:
            collector_id: The collector.
            version: The version that the person saw.
            actor: Who retires it.
            request_id: The API request, if any.

        Returns:
            CollectorChange: The stored record, under its new name, and what is left to do.

        Raises:
            NotFoundError: If there is no such collector (404).
            ConflictError: If it changed since ``version`` (409).
            CollectorRefusedError: If it can't be retired now (409).
            StorageError: If the metadata store fails.
        """
        now = self._clock.now_utc()
        with self._metadata() as uow:
            found = _found(uow, collector_id)
            if found.retired_at is not None:
                raise CollectorRefusedError(f"{found.name} is retired already")
            if found.id in self._own():
                raise CollectorRefusedError(f"{found.name} is the collector of this node; a node "
                                            "can't retire its own")  # fmt: skip
            require_silent(found, self._reported, now)
            taken = {c.name for c in all_collectors(uow)}
            gone = retired(found, now, now.astimezone(self._zone).date(), taken)
            stored = uow.collectors.update(replace(gone, version=version),
                                           writer=found.managed_by)  # fmt: skip
            require_start(uow, found)
            _require_polled(uow, found)
            audit(uow, now, actor, "collector.retire", ("collector", found.id),
                  f"{found.name} is now {stored.name}", request_id)  # fmt: skip
            ended = end(uow, stored, actor=actor, now=now)
            left = [t.label for t in all_tokens(uow) if t.is_live(now)]
            uow.commit()
        return CollectorChange(stored, left_to_do(found.name, ended=ended, tokens=left,
                                                  peer_url=self._peer_url))  # fmt: skip

    def restore(self, collector_id: CollectorId, *, version: int, actor: str,
                request_id: str | None = None) -> CollectorChange:  # fmt: skip
        """Bring a retired collector back, with its old name and its choices.

        Args:
            collector_id: The collector.
            version: The version that the person saw.
            actor: Who restores it.
            request_id: The API request, if any.

        Returns:
            CollectorChange: The stored record, and whether its node needs a new token.

        Raises:
            NotFoundError: If there is no such collector (404).
            ConflictError: If it changed since ``version`` (409).
            CollectorRefusedError: If it is in use, if another one has its name now, or if two
                are in use already (409).
            StorageError: If the metadata store fails.
        """
        now = self._clock.now_utc()
        with self._metadata() as uow:
            found = _found(uow, collector_id)
            if found.retired_at is None:
                raise CollectorRefusedError(f"{found.name} is not retired")
            name = name_before(found)
            if (there := uow.collectors.get_by_name(name)) is not None and there.id != found.id:
                raise CollectorRefusedError(f"another collector has the name {name} now; retire "
                                            "that one first")  # fmt: skip
            stored = uow.collectors.update(replace(restored(found), version=version),
                                           writer=found.managed_by)  # fmt: skip
            require_room(uow, self._own(), stored.id)
            audit(uow, now, actor, "collector.restore", ("collector", found.id),
                  f"{found.name} is {stored.name} again", request_id)  # fmt: skip
            ended = forget(uow, found, now)
            uow.commit()
        return CollectorChange(stored, (AGAIN.format(name),) if ended else ())

    def start(self, collector_id: CollectorId, mode: CollectorMode, *, version: int, actor: str,
              request_id: str | None = None) -> CollectorChange:  # fmt: skip
        """Say what a device gets from a collector when it is added later (MPOS-013).

        Args:
            collector_id: The collector, this node's own too.
            mode: On, Ping only or Off.
            version: The version that the person saw.
            actor: Who sets it.
            request_id: The API request, if any.

        Returns:
            CollectorChange: The stored record, and what it does not change, or only later.

        Raises:
            NotFoundError: If there is no such collector (404).
            ConflictError: If it changed since ``version`` (409).
            CollectorRefusedError: If it is retired, or nobody would poll a new device, or one of
                ``inventory.toml`` (409).
            StorageError: If the metadata store fails.
        """
        now = self._clock.now_utc()
        with self._metadata() as uow:
            found = _found(uow, collector_id)
            if found.retired_at is not None:
                raise CollectorRefusedError(f"{found.name} is retired")
            stored = uow.collectors.update(replace(found, version=version, starts=mode),
                                           writer=found.managed_by)  # fmt: skip
            if mode is CollectorMode.OFF:
                require_start(uow, stored)
                require_filed(uow, stored, self._filed())
            audit(uow, now, actor, "collector.start", ("collector", found.id),
                  f"{found.name}: {found.starts.value} -> {mode.value}", request_id)  # fmt: skip
            filed = sum(d.managed_by == FILE_OWNER and d.mode_at(found.id) is not mode
                        for d in all_devices(uow, include_retired=False))  # fmt: skip
            uow.commit()
        notes = [STAYS]
        if filed:
            notes.append(f"{FILE_OWNER.label} decides for its own devices: the next apply changes "
                         f"up to {counted(filed, 'device')}, those that name {found.name} in no "
                         "list")  # fmt: skip
        return CollectorChange(stored, tuple(notes))


def _found(uow: MetadataUnitOfWork, collector_id: CollectorId) -> Collector:
    """Return a collector, in use or retired.

    Args:
        uow: The open unit of work.
        collector_id: Its ID.

    Returns:
        Collector: The record.

    Raises:
        NotFoundError: If there is none.
    """
    if (found := uow.collectors.get(collector_id)) is None:
        raise NotFoundError("collector", collector_id)
    return found


def _require_polled(uow: MetadataUnitOfWork, gone: Collector) -> None:
    """Refuse to leave a device that no collector polls.

    Args:
        uow: The unit of work in which the collector is retired already.
        gone: The collector, under its old name.

    Returns:
        None

    Raises:
        CollectorRefusedError: With the number of devices, up to ``NAMED`` names, and the command
            that turns another collector on for them.
    """
    others = expected_collectors(uow)
    left = [d for d in all_devices(uow, include_retired=False) if off_everywhere(d, others)]
    if not left:
        return
    say = [f"without {gone.name} no collector would poll {counted(len(left), 'device')}: "
           f"{names_of([d.name for d in left])}"]  # fmt: skip
    ours = [d.name for d in left if d.managed_by != FILE_OWNER]
    if not others:
        say.append("vakr has no other collector")
    elif ours:
        command = shlex.join(["vakr", "device", "collector", others[0].name, "on", *ours[:NAMED]])
        say.append(f"first turn another collector on for them, such as `sudo {command}`")
    if others and len(ours) < len(left):
        say.append(
            f"{FILE_OWNER.label} decides for {len(left) - len(ours)} of them: change it there"
        )
    raise CollectorRefusedError("; ".join(say))
