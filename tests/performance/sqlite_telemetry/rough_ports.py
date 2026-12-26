"""Ports with an uneven newest sample, for the benchmark that compares answers (Appendix E.64).

Every port of ``tele_workload`` is up and has both rates, so an order that lost the ports
without a value would still give the right answer. ``roughen`` gives some ports one more
sample: with no rate, with one, with zeros, with equal rates, or down. Others get no speed, and
some devices get a port that was never polled. The new samples keep the poll of the last ones: a
poll that is not stored is searched for in all of staging, once for each port.

``leave_unused`` takes the samples of some ports away. vakr takes no samples of a port that is
down (E.27 #7), so every unused port of a real network has old samples, or none.

Dependencies:
    tests.performance.sqlite_telemetry.bench_network.
    vakr.adapters.sqlite.telemetry.layout, partitions: The names of the tables.

Safety:
    Writes only to the stores of a benchmark. ``roughen`` writes through the adapters.
    ``leave_unused`` deletes rows, from tables that the partition catalog names.

Example:
    >>> len(SHAPES)
    9
"""

# SQL text interpolates checked partition names and fixed numbers only.
# ruff: noqa: S608

from dataclasses import replace
from typing import Any

from tests.contract import contract_samples as samples
from tests.performance.sqlite_telemetry.bench_network import Network
from vakr.adapters.sqlite.telemetry import SqliteTelemetry
from vakr.adapters.sqlite.telemetry.layout import hot_table
from vakr.adapters.sqlite.telemetry.partitions import tables
from vakr.domain.enums import BaselineState, IfAdminStatus, IfOperStatus
from vakr.domain.ids import BatchId, DeviceId, InterfaceId, ObservationId, new_id
from vakr.domain.quality import Quality

_NO_RATES: dict[str, Any] = dict.fromkeys((
    "in_bps", "out_bps", "in_pps", "out_pps", "in_error_delta", "out_error_delta",
    "in_error_rate", "out_error_rate", "sample_elapsed_us",
))  # fmt: skip
SHAPES: tuple[dict[str, Any], ...] = (
    _NO_RATES | {"baseline_state": BaselineState.NO_BASELINE,
                 "quality": Quality.BASELINE_FIRST_SAMPLE},
    {"in_bps": None, "in_pps": None},
    {"out_bps": None, "out_pps": None},
    {"in_bps": 0.0, "out_bps": 0.0},
    {"in_bps": 0.0, "out_bps": None},
    {"in_bps": 5e9, "out_bps": 5e9},
    {"in_bps": 5e9, "out_bps": 1.0},
    _NO_RATES | {"baseline_state": BaselineState.NO_BASELINE,
                 "quality": Quality.BASELINE_FIRST_SAMPLE, "oper_status": IfOperStatus.DOWN},
    {"in_bps": 0.0, "out_bps": 0.0, "admin_status": IfAdminStatus.DOWN,
     "oper_status": IfOperStatus.DOWN},
)  # fmt: skip
"""What the newest sample of an uneven port says; two shapes have the same largest rate."""
_EACH = 37
"""One port in so many gets a shape; it shares no factor with the ports of a device."""
_NO_SPEED = 211
_NEVER_POLLED = 20
_LATE = 90
"""Devices of each hundred that were polled long enough ago for one more sample."""
_SPREAD = 7919
"""A prime, so that the unused ports are spread over all devices."""
_LAST_DAYS = 25
"""An unused port with samples has its last one on one of so many first days."""


def roughen(network: Network) -> None:
    """Give some ports an uneven newest sample, and add ports without any.

    Args:
        network: The filled stores.

    Returns:
        None

    Raises:
        StorageError: If a store cannot be written.
    """
    place = {device: n for n, device in enumerate(network.topology.devices)}
    wires = [w for w in network.topology.interfaces[::_EACH] if place[w[1]] % 100 < _LATE]
    backend, now = SqliteTelemetry(network.store), network.clock.now_utc()
    for collector in network.topology.collectors:
        found = backend.current.interface_states_of(
            {w[1]: [w[0]] for w in wires}, collector, now=now, most=1000)  # fmt: skip
        backend.writer.write_batch(new_id(BatchId), [
            replace(found[w[0]].observation, observation_id=new_id(ObservationId),
                    timestamp=now, **SHAPES[n % len(SHAPES)])
            for n, w in enumerate(wires) if w[0] in found
        ])  # fmt: skip
    with network.metadata() as uow:
        for wire in network.topology.interfaces[::_NO_SPEED]:
            stored = uow.interfaces.get(InterfaceId(wire[0]))
            assert stored is not None
            uow.interfaces.update_observed(replace(stored, if_high_speed=None, if_speed=None))
        for device in network.topology.devices[::_NEVER_POLLED]:
            uow.interfaces.add(samples.interface(DeviceId(device), "Te0/9/9", if_index=999,
                                                 if_type=6, if_high_speed=10_000))  # fmt: skip
        uow.commit()


def leave_unused(network: Network, percent: int) -> int:
    """Take the samples of some ports away: half keep a few old ones, and half keep none.

    Args:
        network: The filled stores.
        percent: How many of each hundred ports are unused.

    Returns:
        int: Ports that still have a sample in staging.

    Raises:
        StorageError: If the telemetry store cannot be written.
    """
    pick, hot = f"(series_key * {_SPREAD}) % 100", hot_table("obs_iface")
    with network.store.writing() as conn:
        conn.execute(f"DELETE FROM {hot} WHERE {pick} < ?", (percent,))
        for n, table in enumerate(tables(conn, "obs_iface", 0, 1 << 62)):
            conn.execute(f"DELETE FROM {table} WHERE {pick} < ? "
                         f"OR ({pick} < ? AND series_key % {_LAST_DAYS} < ?)",
                         (percent // 2, percent, n))  # fmt: skip
        found = conn.execute(f"SELECT COUNT(DISTINCT series_key) FROM {hot}").fetchone()
    SqliteTelemetry(network.store).build_newest()  # the writer did not see the samples go (E.69)
    return int(found[0])
