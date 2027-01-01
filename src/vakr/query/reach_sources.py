"""Which results say whether a device answers, and what each collector saw (E.2 row 4, E.56).

A device's reachability strategy decides what "Down" means: its pings, its
SNMP answers, or both (ICMP-006 to -014). This module asks the store for just
those results, for many devices at once, one read for each collector and kind.

A collector that only pings a device (MPOS-009) says nothing of its SNMP from
the moment of the choice on, so its pings count, whatever the strategy. What
its SNMP said before still counts for the time before. Its pings are asked for
after every choice, because it may have been Ping only until then; a poll of
``snmp_only`` holds no ping that could say something false. One that is Off is
asked too: it knew something until then (Appendix E.86).

Dependencies:
    vakr.ports.telemetry.changes: The reads.
    vakr.domain: Devices, strategies, windows.

Safety:
    Read-only and bounded: a window, and the devices named.

Example:
    >>> [k.value for k in kinds_of(ReachabilityStrategy.SNMP_FALLBACK)]
    ['icmp', 'snmp_device']
"""

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass

from vakr.domain.catalog import Collector
from vakr.domain.collector_choice import CollectorChoice, CollectorMode
from vakr.domain.enums import ObservationType, ReachabilityStrategy, strategy_in_force
from vakr.domain.ids import DeviceId
from vakr.domain.inventory import Device
from vakr.domain.series import TimeWindow
from vakr.domain.timestamps import to_epoch_us
from vakr.ports.telemetry.change_marks import ReachRun
from vakr.ports.telemetry.changes import ChangeQuery
from vakr.query.settings import QuerySettings

_KINDS = {
    ReachabilityStrategy.SNMP_ONLY: (ObservationType.SNMP_DEVICE,),
    ReachabilityStrategy.SNMP_FALLBACK: (ObservationType.ICMP, ObservationType.SNMP_DEVICE),
}
"""What proves an answer where the pings alone do not."""


def kinds_of(strategy: ReachabilityStrategy) -> tuple[ObservationType, ...]:
    """Return the results that must all be lost before a device is Down (E.2 row 4).

    Args:
        strategy: The strategy in force.

    Returns:
        tuple[ObservationType, ...]: The pings, the SNMP results, or both.

    Raises:
        None
    """
    return _KINDS.get(strategy, (ObservationType.ICMP,))


@dataclass(frozen=True, slots=True)
class ReachSources:
    """The sources of a set of devices.

    Attributes:
        changes: The store's reads.
        collectors: The collectors.
        settings: The default strategy.
    """

    changes: ChangeQuery
    collectors: Sequence[Collector]
    settings: QuerySettings

    def asked(
        self, devices: Sequence[Device]
    ) -> Iterator[tuple[Collector, ObservationType, list[DeviceId]]]:
        """Yield each read that a set of devices needs.

        Args:
            devices: The devices.

        Returns:
            Iterator: The collector, the kind of result, and the devices to name.

        Raises:
            None
        """
        proof = [(d, kinds_of(strategy_in_force(d.admin_state,
                                                d.reachability or self.settings.strategy)))
                 for d in devices]  # fmt: skip
        for collector in self.collectors:
            by_kind: dict[ObservationType, list[DeviceId]] = {}
            for d, kinds in proof:
                pinged = d.choice_at(collector.id) is not None
                for kind in dict.fromkeys((*kinds, ObservationType.ICMP)) if pinged else kinds:
                    by_kind.setdefault(kind, []).append(d.id)
            for kind, ids in by_kind.items():
                yield collector, kind, ids

    def lossy(self, devices: Sequence[Device], window: TimeWindow) -> list[Device]:
        """Return the devices that some collector lost at least once.

        Args:
            devices: The devices.
            window: The window.

        Returns:
            list[Device]: Those, in the same order; no other device can have been down.

        Raises:
            StorageError: If the store cannot be read.
        """
        found: set[DeviceId] = set()
        for collector, kind, ids in self.asked(devices):
            found |= self.changes.lossy(kind, collector.id, ids, window)
        return [d for d in devices if d.id in found]

    def intervals(self, devices: Sequence[Device], window: TimeWindow) -> dict[DeviceId, int]:
        """Return the longest poll interval of each device, at any collector.

        A result counts until it is stale, and that depends on the interval in force. With
        too short a one, a collector would seem to know nothing between two of its polls.

        Args:
            devices: The devices.
            window: The window.

        Returns:
            dict[DeviceId, int]: Seconds; a device without a poll record is left out.

        Raises:
            StorageError: If the store cannot be read.
        """
        found: dict[DeviceId, int] = {}
        for collector in self.collectors:
            read = self.changes.intervals(collector.id, [d.id for d in devices], window)
            for device, seconds in read.items():
                found[device] = max(found.get(device, 0), seconds)
        return found

    def runs(
        self, devices: Sequence[Device], window: TimeWindow, gap_us: int,
        holds_us: Mapping[DeviceId, int],
    ) -> dict[DeviceId, list[tuple[str, tuple[ReachRun, ...]]]]:  # fmt: skip
        """Return what each source saw of each device.

        Args:
            devices: The devices.
            window: The window.
            gap_us: The longest pause inside one run.
            holds_us: How long a result of each device counts.

        Returns:
            dict[DeviceId, list[tuple[str, tuple[ReachRun, ...]]]]: The collector's position and
            its runs, for each source with a result. Those of one that is Off end with the
            choice, as its part in the state does.

        Raises:
            StorageError: If the store cannot be read.
        """
        found: dict[DeviceId, list[tuple[str, tuple[ReachRun, ...]]]] = {}
        by_id = {d.id: d for d in devices}
        for collector, kind, ids in self.asked(devices):
            read = self.changes.reach_runs(kind, collector.id, ids, window, gap_us)
            for device, runs in read.items():
                choice = by_id[device].choice_at(collector.id)
                known = runs
                if choice is not None and choice.mode is CollectorMode.OFF:
                    known = _until(runs, choice, holds_us[device])
                found.setdefault(device, []).append((collector.position, known))
        return found


def _until(runs: Sequence[ReachRun], off: CollectorChoice, hold_us: int) -> tuple[ReachRun, ...]:
    """End what a collector knew of a device with the moment in which it was set to Off.

    Args:
        runs: Its runs, oldest first.
        off: The choice.
        hold_us: How long a result counts. A run counts that long after its end, so it ends
            that much earlier here.

    Returns:
        tuple[ReachRun, ...]: The runs that began before.

    Raises:
        None
    """
    off_us = to_epoch_us(off.since)
    return tuple(r._replace(end_us=min(r.end_us, off_us - hold_us))
                 for r in runs if r.start_us < off_us)  # fmt: skip
