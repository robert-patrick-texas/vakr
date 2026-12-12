"""RATE-T10: a burst above a circuit's rate, from the collector through SQLite to the view.

The circuit is limited to 100 Mb/s on a port that reports 250 Mb/s. The collector reads
the interface record, derives a rate of 200 Mb/s, and stores it; the view
reads it back. The circuit's rate changes the percentage and nothing that
is stored (RATE-005, RATE-008, RATE-009, E.41 decision 14).

Dependencies:
    pytest; the SQLite adapters; vakr.app.collector; vakr.query.

Example:
    $ uv run pytest tests/unit/app/collector/test_col_circuit_burst.py
"""

from dataclasses import replace
from pathlib import Path

import pytest

from tests.contract import contract_samples as samples
from tests.unit.adapters.sqlite.sqlite_testkit import migrated_store
from tests.unit.app.collector.col_fakes import CID, counter_sample, iface, make_device
from vakr.adapters.sqlite.metadata import METADATA_FILE, sqlite_uow_factory
from vakr.adapters.sqlite.telemetry import (
    TELEMETRY_FILE,
    SqliteTelemetry,
    SqliteTelemetryStore,
    telemetry_migrations,
)
from vakr.app.collector.baselines import BaselineStore
from vakr.app.collector.capacity import load_capacity
from vakr.app.collector.derive import DeriveContext, derive_observation
from vakr.domain.enums import CounterFamily, UptimeContinuity
from vakr.domain.ids import BatchId, PollId, new_id
from vakr.domain.interface_observations import InterfaceObservation
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.domain.quality import Quality
from vakr.ports.clock import ManualClock
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.query import StatusQueries

DEVICE = make_device(1)
CIRCUIT = InterfaceAnnotation(down_bps=100_000_000, up_bps=100_000_000, port_bps=100_000_000)
BURST = 200_000_000 * 60 // 8  # octets in one minute at 200 Mb/s
WRAP = 2**32


def collected(
    uow: MetadataUnitOfWorkFactory, family: CounterFamily, start: int, end: int
) -> InterfaceObservation:
    """Derive the second of two polls a minute apart, as the collector does.

    Args:
        uow: Units of work on the metadata database.
        family: Counter family.
        start: Inbound octets of the first poll.
        end: Inbound octets of the second.

    Returns:
        InterfaceObservation: What the collector stores.

    Raises:
        None
    """
    capacity, baselines = load_capacity(uow, DEVICE.id)[iface(1)], BaselineStore()
    ctx = DeriveContext(new_id(PollId), CID, DEVICE.id, 60.0, UptimeContinuity.CONTINUOUS, "boot")
    # Only the inbound counter moves, so a wrap is judged on that one alone.
    first, second = (
        replace(counter_sample(3, at, octets, family=family), out_octets=0, in_packets=0,
                out_packets=0) for at, octets in ((0.0, start), (60.0, end))
    )  # fmt: skip
    derive_observation(first, baselines, capacity, ctx)
    return derive_observation(second, baselines, capacity, ctx)


@pytest.mark.parametrize("note", [CIRCUIT, InterfaceAnnotation()], ids=["circuit", "no circuit"])
def test_rate_t10_a_burst_is_stored_unflagged_and_reads_above_100_percent(
    tmp_path: Path, note: InterfaceAnnotation
) -> None:
    """RATE-T10: 200% of the circuit, no over-capacity flag, and a wrap judged by the line rate.

    Args:
        tmp_path: Directory for the databases.
        note: The annotation; without a circuit the same samples are stored.

    Returns:
        None

    Raises:
        None
    """
    metadata = migrated_store(tmp_path / METADATA_FILE)
    uow = sqlite_uow_factory(metadata)
    port = samples.interface(DEVICE.id, "Gi0/0/0", if_type=6, if_speed=250_000_000,
                             if_high_speed=250, annotation=note)  # fmt: skip
    with uow() as tx:
        tx.collectors.add(replace(samples.collector("east"), id=CID))
        tx.devices.add(DEVICE)
        tx.interfaces.add(replace(port, id=iface(1)))
        tx.commit()
    burst = collected(uow, CounterFamily.HC64, 0, BURST)
    wrapped = collected(uow, CounterFamily.LEGACY32, WRAP - 1000, BURST - 1000)
    telemetry_migrations(tmp_path / TELEMETRY_FILE).migrate()
    store = SqliteTelemetryStore(tmp_path / TELEMETRY_FILE)
    try:
        SqliteTelemetry(store).writer.write_batch(new_id(BatchId), [burst])
        queries = StatusQueries(uow, lambda: SqliteTelemetry(store),
                                clock=ManualClock(burst.timestamp))  # fmt: skip
        detail = queries.device_detail(DEVICE.name)
    finally:
        store.close()
        metadata.close()
    # At 100 Mb/s a 32-bit counter cannot wrap in this minute; at the port's 250 Mb/s it can.
    assert Quality.COUNTER_WRAP_32 in wrapped.quality
    for stored in (burst, wrapped):
        assert stored.in_bps == 200_000_000.0
        assert Quality.RATE_EXCEEDS_CAPACITY not in stored.quality
    assert detail is not None
    (row,) = detail.interfaces
    assert row.in_util.text == ("200.0%" if note is CIRCUIT else "80.0%")
