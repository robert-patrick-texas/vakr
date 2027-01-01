"""The inventory of a peer's collector: it reads, and never writes metadata (ADR-024, E.84).

Identity belongs to the primary, so a peer polls with the interfaces that it
copied, and throws away what its own discovery finds. One kind of device is
different (MPOS-010): the primary does not read it, by a person's choice, and
this node does. The peer then reads the device's object sets too, as a primary
would, and keeps the walk in ``WalkStore``, where the primary takes it.

``unwalked`` names the devices of that kind that have no walk yet. Discovery
walks them soon and not at their daily slot (``discovery_due`` rule 7), also
after a restart, because the walks are files.

Dependencies:
    vakr.replication.walks: The walks that the primary takes.
    vakr.app.collector.discovery_sets: The contract for reading object sets.

Safety:
    Writes no metadata. The walks hold no credential. Re-plans and discoveries use it
    from several worker threads: one lock guards ``unwalked`` and the kept walks.

Example:
    >>> PeerInventory.__name__
    'PeerInventory'
"""

import logging
import threading
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from vakr.collectors.snmp import PollPlan, plan_from_discovery
from vakr.discovery import DiscoveryResult
from vakr.domain.ids import CollectorId, DeviceId
from vakr.domain.set_values import StoredSet
from vakr.inventory.service_sets import SetContext
from vakr.replication.walk_store import WalkStore
from vakr.replication.walks import Walk, handed_over

_LOG = logging.getLogger(__name__)


class PeerInventory:
    """An inventory source that never writes replicated metadata (ADR-024).

    A peer takes inventory, identities, and interface lifecycle from the
    primary, so this wrapper offers an allow-list: the reads the collector
    plans from (``devices``, ``change_counter``, ``poll_plan``,
    ``set_context``), the in-memory policy swap of a reload
    (``replace_policy``), and the two writes of a discovery (``record_sets``,
    ``record_discovery``), which keep a walk for the primary or nothing.
    Anything else, such as ``record_discovery_report`` or the Stage 1
    lifecycle writer ``record_stage1_status`` (E.6), does not exist here, so a
    new write method of the inventory service cannot reach a peer's metadata
    by accident. The peer still records its own interface status observations:
    they are telemetry, owned by its collector.

    Attributes:
        unwalked: The devices that the primary does not read and that have no walk yet.
    """

    def __init__(self, inner: Any, own: CollectorId, walks: WalkStore | None = None) -> None:
        """Wrap a source.

        Args:
            inner: The real inventory source.
            own: This collector.
            walks: Where walks are kept for the primary; ``None`` keeps none
                (``vakr collector once``).

        Returns:
            None

        Raises:
            None
        """
        self._inner, self._own, self._walks = inner, own, walks
        self._handed: frozenset[DeviceId] = frozenset()
        self.unwalked: frozenset[DeviceId] = frozenset()
        self._lock = threading.Lock()
        self._sets: dict[DeviceId, tuple[tuple[StoredSet, ...], tuple[str, ...]]] = {}

    def devices(self) -> Any:
        """Return the devices to poll (read), and note which of them the primary does not read.

        Args:
            None

        Returns:
            Any: The wrapped source's devices.

        Raises:
            StorageError: If metadata cannot be read.
        """
        found = self._inner.devices()
        if self._walks is not None:
            self._handed = frozenset(d.id for d in found if handed_over(d, self._own))
            try:
                with self._lock:
                    self.unwalked = self._handed - self._walks.retain(self._handed)
            except OSError as exc:  # polling goes on; the folder of walks is no part of a plan
                _LOG.warning("cannot read the walks kept for the primary: %s", exc.strerror,
                             extra={"event_id": "replication.walks_unavailable"})  # fmt: skip
        return found

    def change_counter(self) -> int:
        """Return the inventory change counter (read).

        Args:
            None

        Returns:
            int: The counter.

        Raises:
            StorageError: If metadata cannot be read.
        """
        return self._inner.change_counter()

    def poll_plan(self, device_id: DeviceId) -> PollPlan | None:
        """Return a device's plan from replicated metadata (read).

        Args:
            device_id: The device.

        Returns:
            PollPlan | None: The plan.

        Raises:
            NotFoundError: If inventory no longer knows the device.
        """
        return self._inner.poll_plan(device_id)

    def replace_policy(self, *args: Any, **kwargs: Any) -> None:
        """Swap the in-memory collection policy on reload; nothing is written.

        Args:
            *args: As the wrapped source's ``replace_policy``.
            **kwargs: As the wrapped source's ``replace_policy``.

        Returns:
            None

        Raises:
            AttributeError: If the wrapped source has no such method.
        """
        self._inner.replace_policy(*args, **kwargs)

    def reads_sets(self, device_id: DeviceId) -> bool:
        """Tell whether a discovery here reads a device's object sets: only where the primary won't.

        Args:
            device_id: The device.

        Returns:
            bool: True for a device that the primary does not read.

        Raises:
            None
        """
        return device_id in self._handed

    def set_context(self, device_id: DeviceId) -> SetContext:
        """Return what the read of a device's sets needs, from replicated metadata (read).

        Args:
            device_id: The device.

        Returns:
            SetContext: As the wrapped source's ``set_context``.

        Raises:
            NotFoundError: If inventory no longer knows the device.
        """
        return self._inner.set_context(device_id)

    def record_sets(
        self, device_id: DeviceId, reads: Sequence[StoredSet], drop: Sequence[str]
    ) -> None:
        """Hold the sets of a running discovery until ``record_discovery`` keeps the whole walk.

        Args:
            device_id: The device.
            reads: Each read with its values.
            drop: Names of the stored sets that the device no longer takes.

        Returns:
            None

        Raises:
            None
        """
        self._sets[device_id] = (tuple(reads), tuple(drop))

    def record_discovery(self, device_id: DeviceId, result: DiscoveryResult,
                         now: datetime) -> PollPlan:  # noqa: ARG002 - contract  # fmt: skip
        """Answer the replicated plan, and keep the walk of a device that the primary does not read.

        Args:
            device_id: The device.
            result: What discovery found.
            now: When it finished (unused).

        Returns:
            PollPlan: The plan from replicated metadata, or an empty one: no interface is
            collected that the primary has not named.

        Raises:
            NotFoundError: If inventory no longer knows the device.
            OSError: If the walk cannot be kept; discovery tries again with its backoff.
        """
        sets = self._sets.pop(device_id, None)
        plan = self._inner.poll_plan(device_id)
        if sets and device_id in self._handed and self._walks is not None:
            with self._lock:
                self._walks.keep(Walk(device_id, self._own, result, *sets))
                self.unwalked -= {device_id}
        return plan if plan is not None else plan_from_discovery(result, lambda _i: False)
