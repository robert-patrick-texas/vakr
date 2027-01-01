"""End-to-end telemetry: history with known gaps and losses, then a live collector (WEB-T04/T05).

Times are relative to ``anchor``, the seed's "now" aligned down to the
minute, and polls are one per 60 s (the E.9 default):

- ``core1``: 24 h of polls. Probe losses at fixed offsets: 1 of 5 lost at
  ``anchor - 60 min`` (20 %), 2 of 5 at ``- 50 min`` (40 %), all 5 at
  ``- 40 min`` (100 %; SNMP skipped), for the smoke graph (ICMP-009).
- ``core1/Gi0/0/1`` (and ``Gi0/0/2``): 24 h of interface samples, with no
  samples at all from ``- 209 min`` to ``- 181 min`` (a 30-minute gap), a
  ``BASELINE_GAP`` sample at ``- 180 min`` and a ``BASELINE_DISCONTINUITY``
  sample at ``- 120 min`` (no rates: UI-010), inbound errors from ``- 35``
  to ``- 30 min``, and oper status down from ``- 300`` to ``- 291 min``.
- Other interfaces: 6 h (``core1``) or 1 h of samples; other devices: 1 h
  of polls, except ``branch9``, whose last poll is ``- 15 min`` (stale).
- ``branch3`` answered until ``DOWN_SINCE``; ``dist1`` gave no answer in its
  maintenance, and two of its ports have a status record since when they are not up.
- In the scenario ``groups``, a circuit has no sample in its ``outage`` and three status
  records, and the others carry a third more traffic meanwhile (``busier``). None of them
  has a sample with oper status down.
- In the scenario ``campus``, a ``fell`` device is down since ``DOWN_SINCE`` too, and a
  ``slow`` one is slow from ``- 179 min`` on, each with 24 h of polls.
- Collector ``east`` reports healthy; ``west`` last reported 60 min ago,
  so the API judges it unavailable (WEB-T07).

``LiveCollector.tick`` then writes one fresh poll per minute for every
device the plan keeps polling, so freshness (E.3) never decays during a
long browser run.

Dependencies:
    vakr.adapters.sqlite.telemetry: The store and batch writer.
    tests.e2e.observations: The observation builders.

Safety:
    Writes only to the relocated install's ``telemetry.db``.

Example:
    >>> LOSS_OFFSETS[40]
    'down'
"""

from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path

from tests.contract import contract_samples as samples
from tests.e2e.fleet import (
    DOWN,
    DOWN_SINCE,
    FELL,
    MAINTENANCE_MINUTES,
    POLLED,
    SLOW,
    STALE,
    DeviceSpec,
    IfaceSpec,
)
from tests.e2e.metadata import Seeded
from tests.e2e.observations import (
    BOOT_UPTIME_S,
    device_rows,
    probe_rtts,
    sample_row,
    status_rows,
)
from vakr.adapters.sqlite.telemetry import TELEMETRY_FILE, SqliteTelemetry, SqliteTelemetryStore
from vakr.domain.catalog import Collector
from vakr.domain.collector_choice import CollectorMode
from vakr.domain.enums import CollectorState
from vakr.domain.ids import BatchId, PollId, new_id
from vakr.domain.observations import Observation
from vakr.domain.quality import Quality

MINUTE = timedelta(minutes=1)
GAP_MINUTES = range(181, 210)
"""Offsets (minutes before the anchor) with no samples on the 24-hour interfaces."""
INVALID_AT = {180: Quality.BASELINE_GAP, 120: Quality.BASELINE_DISCONTINUITY}
ERROR_MINUTES = range(30, 36)
OPER_DOWN_MINUTES = range(291, 301)
LOSS_OFFSETS = {60: "one", 50: "loss", 40: "down"}
"""``core1`` polls with lost probes: one lost, two lost, all lost."""
STALE_AGE = 15
SLOW_AGE = 3 * 60
"""Minutes before the anchor since when a ``slow`` device is slow."""
BATCH = 20_000


def _history_minutes(spec: DeviceSpec) -> range:
    """Return the poll offsets (minutes before the anchor) to seed for a device.

    Args:
        spec: The device's plan.

    Returns:
        range: Offsets, oldest first is not required.

    Raises:
        None
    """
    if spec.behavior in (FELL, SLOW):
        return range(0, 24 * 60)
    if spec.behavior == STALE:
        return range(STALE_AGE, STALE_AGE + 60)
    return range(0, spec.history_h * 60) if spec.behavior in POLLED else range(0)


def _rtts_for(name: str, behavior: str, offset: int, minute: int) -> tuple[int | None, ...]:
    """Return the probe group of one historical poll.

    Args:
        name: Device name.
        behavior: Planned behaviour.
        offset: Minutes before the anchor.
        minute: Minutes since the epoch.

    Returns:
        tuple: Five RTTs.

    Raises:
        None
    """
    special = LOSS_OFFSETS.get(offset) if name == "core1" else None
    if special == "one":
        rtts = list(probe_rtts(minute, "ok"))
        rtts[2] = None
        return tuple(rtts)
    if name == "dist1" and offset in MAINTENANCE_MINUTES:
        special = DOWN
    if special is not None:
        return probe_rtts(minute, special)
    if behavior in (DOWN, FELL):
        return probe_rtts(minute, "ok" if offset > DOWN_SINCE else DOWN)
    if behavior == SLOW:
        return probe_rtts(minute, SLOW if offset < SLOW_AGE else "ok")
    return probe_rtts(minute, "ok" if behavior == STALE else behavior)


def _drops_at(spec: IfaceSpec, offset: int, errors: int) -> int | None:
    """Return what one sample of a port says of its drops, as ``sample_row`` takes it (E.57).

    Args:
        spec: The port's plan.
        offset: Minutes before the anchor.
        errors: The sample's inbound errors.

    Returns:
        int | None: Outbound drops; -1 without the counters; ``None`` before the update that
        reads them.

    Raises:
        None
    """
    if offset >= spec.drops_since_h * 60:
        return None
    if not spec.counts_drops:
        return -1
    return 5 * errors if spec.drops is None else spec.drops


def _samples(
    seeded: Seeded, name: str, at: datetime, offset: int, pid: PollId, collector: Collector
) -> Iterator[Observation]:
    """Yield the interface samples of one historical poll of a device.

    Args:
        seeded: The stored fleet.
        name: Device name.
        at: Poll time.
        offset: Minutes before the anchor.
        pid: Poll ID.
        collector: The collector that read them.

    Returns:
        Iterator[Observation]: Samples of the interfaces whose history reaches this far.

    Raises:
        None
    """
    for salt, (key, iface) in enumerate(seeded.interfaces.items()):
        spec = seeded.iface_specs[key]
        first = spec.down_min + 1 if spec.down_min else 0
        if not key.startswith(f"{name}/") or not first <= offset < spec.history_h * 60:
            continue
        long = spec.history_h >= 24
        if offset in spec.outage or (long and offset in GAP_MINUTES):
            continue
        errors = 3 if long and offset in ERROR_MINUTES else spec.errors
        invalid = INVALID_AT.get(offset) if long else None
        if spec.outage and offset == spec.outage.start - 1:
            invalid = Quality.BASELINE_GAP  # the first reading after an outage gives no rate
        speed = spec.speed_mbps * (4 / 3 if offset in spec.busier else 1)
        # A sum shows its true lack alone: a sample of a port that is down is of older releases.
        fell = long and offset in OPER_DOWN_MINUTES and not (spec.outage or spec.busier)
        yield sample_row(iface, collector, at, pid, speed_mbps=speed, salt=salt,
                         invalid=invalid, errors=errors,
                         drops=_drops_at(spec, offset, errors),
                         oper_down=fell)  # fmt: skip


def _poll(
    seeded: Seeded, name: str, at: datetime, offset: int, boot: datetime
) -> Iterator[Observation]:
    """Yield one poll of a device by each healthy collector that is not Off for it.

    The traffic is that of the first one that reads SNMP: ``east``, but for a device that a
    person took from it (``DeviceSpec.choices``).

    Args:
        seeded: The stored fleet.
        name: Device name.
        at: Poll time.
        offset: Minutes before the anchor; 0 for a poll after it.
        boot: When the device's agent started.

    Returns:
        Iterator[Observation]: Polls, probes, SNMP replies, and samples.

    Raises:
        None
    """
    spec = seeded.specs[name]
    probes = _rtts_for(name, spec.behavior, offset, int(at.timestamp() // 60))
    rtts = tuple(None if r is None else r + spec.delay_us for r in probes)
    planned = name == "dist1" and offset in MAINTENANCE_MINUTES
    marks = Quality.MAINTENANCE if planned else Quality.NONE
    chosen = {p: seeded.devices[name].choice_at(seeded.collectors[p].id) for p in seeded.healthy}
    modes = {p: c.mode_then(at) if c else CollectorMode.ON for p, c in chosen.items()}
    reads = next((p for p, mode in modes.items() if mode is CollectorMode.ON), None)
    for position, mode in modes.items():
        if mode is CollectorMode.OFF:
            continue
        collector = seeded.collectors[position]
        pid, rows = device_rows(seeded.devices[name], collector, at, rtts, boot, marks,
                                ping_only=mode is CollectorMode.PING)  # fmt: skip
        yield from rows
        if position == reads:
            yield from _samples(seeded, name, at, offset, pid, collector)


def history(seeded: Seeded, anchor: datetime) -> Iterator[Observation]:
    """Yield every historical observation of the plan.

    Args:
        seeded: The stored fleet.
        anchor: The seed's "now", aligned to the minute (UTC).

    Returns:
        Iterator[Observation]: Polls, probes, SNMP replies, samples, and health.

    Raises:
        None
    """
    boot = anchor - timedelta(seconds=BOOT_UPTIME_S)
    for name, spec in seeded.specs.items():
        for offset in _history_minutes(spec):
            yield from _poll(seeded, name, anchor - offset * MINUTE, offset, boot)
    for key, spec in seeded.iface_specs.items():
        if spec.down_min or spec.outage:
            began = anchor - timedelta(hours=spec.history_h)
            stopped = anchor - (spec.down_min or spec.outage[-1]) * MINUTE
            back = anchor - (spec.outage.start - 1) * MINUTE if spec.outage else None
            yield from status_rows(seeded.interfaces[key], seeded.collectors["east"], began,
                                   stopped, shut=spec.shut, back=back)  # fmt: skip
    for position, collector in seeded.collectors.items():
        fresh = position in seeded.healthy
        yield samples.health(collector.id, anchor if fresh else anchor - 60 * MINUTE,
                             state=CollectorState.HEALTHY,
                             **({"spool_used_pct": 1.5} if fresh else {}))  # fmt: skip


def write_all(backend: SqliteTelemetry, rows: Iterator[Observation]) -> int:
    """Write observations in bounded batches, as ingestion does.

    Args:
        backend: The telemetry backend.
        rows: Observations.

    Returns:
        int: How many were written.

    Raises:
        None
    """
    total, batch = 0, []
    for row in rows:
        batch.append(row)
        if len(batch) >= BATCH:
            backend.writer.write_batch(new_id(BatchId), batch)
            total, batch = total + len(batch), []
    if batch:
        backend.writer.write_batch(new_id(BatchId), batch)
        total += len(batch)
    return total


class LiveCollector:
    """Keeps the polled devices fresh while the browser tests run."""

    def __init__(self, state_dir: Path, seeded: Seeded, anchor: datetime) -> None:
        """Open the telemetry store for writing.

        Args:
            state_dir: The install's state directory.
            seeded: The stored fleet.
            anchor: Time of the newest seeded poll.

        Returns:
            None

        Raises:
            None
        """
        self.store = SqliteTelemetryStore(state_dir / TELEMETRY_FILE)
        self.backend = SqliteTelemetry(self.store)
        self.seeded = seeded
        self.last_poll = anchor
        self.boot = anchor - timedelta(seconds=BOOT_UPTIME_S)

    def seed(self, anchor: datetime) -> int:
        """Write the whole history.

        Args:
            anchor: The seed's "now".

        Returns:
            int: Observations written.

        Raises:
            None
        """
        return write_all(self.backend, history(self.seeded, anchor))

    def tick(self, now: datetime) -> int:
        """Write the next poll of every kept device when a 60 s interval has passed, and health.

        Args:
            now: The current time (UTC).

        Returns:
            int: Observations written.

        Raises:
            None
        """
        rows: list[Observation] = [
            samples.health(self.seeded.collectors[position].id, now, state=CollectorState.HEALTHY,
                           spool_used_pct=1.5) for position in self.seeded.healthy]  # fmt: skip
        if now - self.last_poll >= MINUTE:
            at = self.last_poll + MINUTE * int((now - self.last_poll) / MINUTE)
            for name, spec in self.seeded.specs.items():
                if spec.behavior not in POLLED:
                    continue
                rows += _poll(self.seeded, name, at, 0, self.boot)
            self.last_poll = at
        return write_all(self.backend, iter(rows))

    def close(self) -> None:
        """Close the store.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        self.store.close()
