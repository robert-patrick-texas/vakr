"""BAK-T02: a telemetry backup, restored as the guide says, reads back value for value.

The database guide's restore moves the database and its WAL aside and puts
the backup in its place. Through the adapter, the restored file then gives
the same native observations, rollups and current state as before, and a
gap is still a gap, never a zero (SVC-008). Current state has no table of
its own (ADR-021): it is read from the restored observations. The ranking
projection, which has tables, builds again from them (STATE-002).

Dependencies:
    pytest; the SQLite telemetry adapter, the samples of the contract tests,
    and the collector's ranking projector.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/test_bak_t02_restore.py
"""

from collections.abc import Iterator, Sequence
from contextlib import closing
from datetime import UTC, timedelta
from pathlib import Path

import pytest

from tests.contract import contract_samples as s
from tests.contract.contract_ranking_projection import WINDOWS, expected, fleet, scans
from tests.contract.contract_ranking_projection import write as write_all
from tests.unit.adapters.sqlite.sqlite_testkit import restore_as_the_guide_says
from tests.unit.adapters.sqlite.telemetry.telemetry_testkit import (
    BUCKET,
    MINUTE,
    T0,
    bucket,
    open_store,
    write,
)
from vakr.adapters.sqlite.telemetry import (
    SqliteTelemetry,
    SqliteTelemetryStore,
    telemetry_migrations,
)
from vakr.app.collector.ranking_projector import RankingProjector
from vakr.domain.enums import ObservationType
from vakr.domain.ids import CollectorId, DeviceId
from vakr.domain.observations import InterfaceObservation, Observation
from vakr.domain.paging import MAX_PAGE_LIMIT, PageRequest
from vakr.domain.series import Metric, TimeWindow
from vakr.domain.state import CurrentDeviceState, CurrentInterfaceState, RollupBucket

SPAN = WINDOWS[0]
"""The three hours that the samples cover."""

GAP = TimeWindow(T0 + 60 * MINUTE, T0 + 80 * MINUTE)
"""Twenty minutes with no sample of any interface."""

NOW = T0 + 185 * MINUTE

type Fleet = tuple[list[InterfaceObservation], list[CollectorId]]


@pytest.fixture
def samples() -> Fleet:
    """Return three hours of samples with a gap: two collectors, three interfaces each.

    Args:
        None

    Returns:
        Fleet: The samples and the collectors.

    Raises:
        None
    """
    rows, collectors = fleet()
    return [o for o in rows if not GAP.contains(o.timestamp)], collectors


@pytest.fixture
def store(tmp_path: Path) -> Iterator[SqliteTelemetryStore]:
    """Open an empty telemetry database and close it after the test.

    Args:
        tmp_path: Directory for the database.

    Returns:
        Iterator[SqliteTelemetryStore]: Yields the store.

    Raises:
        None
    """
    opened = open_store(tmp_path)
    yield opened
    opened.close()


def restored(store: SqliteTelemetryStore, after: Sequence[Observation]) -> SqliteTelemetryStore:
    """Back up the live store, write ``after``, then restore the backup and open it.

    The old file has its WAL beside it, as on a host that was cut off. A WAL
    that stays there would be applied to the restored file.

    Args:
        store: The open store; closed on return.
        after: What the store gets once the backup is written.

    Returns:
        SqliteTelemetryStore: The restored file, open.

    Raises:
        None
    """
    copy = telemetry_migrations(store.path).backup(store.path.parent / "backups", UTC)
    write(SqliteTelemetry(store), after)
    logs = [store.path.with_name(f"{store.path.name}-{end}") for end in ("wal", "shm")]
    left = [log.read_bytes() for log in logs]
    store.close()  # a clean end removes both; a host that was cut off leaves them
    for log, data in zip(logs, left, strict=True):
        log.write_bytes(data)
    restore_as_the_guide_says(copy, store.path)
    return SqliteTelemetryStore(store.path)


def device_rows(device: DeviceId, collector: CollectorId) -> list[Observation]:
    """Return a device's own observations over the span, with the gap.

    Args:
        device: The device.
        collector: Who measured it.

    Returns:
        list[Observation]: ICMP, SNMP and poll records, one of each a minute.

    Raises:
        None
    """
    times = [t for m in range(180) if not GAP.contains(t := T0 + m * MINUTE)]
    build = (s.icmp, s.snmp, s.poll)
    return [make(device, collector, t) for t in times for make in build]


def rollups(iface: InterfaceObservation) -> list[RollupBucket]:
    """Return a full bucket and an empty one for an interface metric and an ICMP one.

    Args:
        iface: Any sample, for its interface, device and collector.

    Returns:
        list[RollupBucket]: Each metric's two buckets, oldest first.

    Raises:
        None
    """
    empty = dict.fromkeys(("minimum", "mean", "p95", "maximum")) | {
        "sample_count": 0, "valid_count": 0}  # fmt: skip
    return [
        bucket(subject, iface.collector_id, metric, T0 + k * BUCKET, 250.0, **over)
        for subject, metric in ((iface.interface_id, Metric.IN_BPS),
                                (iface.device_id, Metric.RTT_MEDIAN_US))
        for k, over in ((0, {}), (4, empty))
    ]  # fmt: skip


def current(
    backend: SqliteTelemetry, of: InterfaceObservation
) -> tuple[CurrentDeviceState, CurrentInterfaceState]:
    """Read the current state of a sample's device and interface at ``NOW``.

    Args:
        backend: The backend to read.
        of: Any sample, for its interface, device and collector.

    Returns:
        tuple[CurrentDeviceState, CurrentInterfaceState]: Both states.

    Raises:
        AssertionError: If either has no state.
    """
    device = backend.current.device_state(of.device_id, of.collector_id, now=NOW)
    iface = backend.current.interface_state(of.interface_id, of.collector_id, now=NOW)
    assert device is not None
    assert iface is not None
    return device, iface


def test_bak_t02_a_restored_backup_reads_back_native_and_rollup_observations(
    store: SqliteTelemetryStore, samples: Fleet
) -> None:
    """BAK-T02, SVC-008: every value reads back equal, the gap is a gap, later rows are gone.

    Args:
        store: The telemetry database.
        samples: Interface samples and their collectors.

    Returns:
        None

    Raises:
        None
    """
    rows, (east, _) = samples
    first = rows[0]
    own = device_rows(first.device_id, east)
    buckets = rollups(first)
    backend = SqliteTelemetry(store)
    write_all(backend, rows)
    write(backend, own)
    backend.maintain(T0 + 170 * MINUTE)  # the backup holds day tables and staged rows
    backend.rollups.write(buckets)
    late = s.sample(first.device_id, first.interface_id, east, T0 + 184 * MINUTE)
    with closing(restored(store, [late])) as reopened:
        back = SqliteTelemetry(reopened)
        page = PageRequest(limit=MAX_PAGE_LIMIT)
        whole = TimeWindow(T0, NOW)
        got: list[Observation] = []
        for iface in {o.interface_id for o in rows}:
            got += back.query.read_raw(ObservationType.INTERFACE, iface, whole, page).items
        for kind in (
            ObservationType.ICMP,
            ObservationType.SNMP_DEVICE,
            ObservationType.DEVICE_POLL,
        ):
            got += back.query.read_raw(kind, first.device_id, whole, page).items
        assert len(got) == len(rows) + len(own)
        assert {o.observation_id: o for o in got} == {o.observation_id: o for o in (*rows, *own)}
        assert [
            b for subject, metric in ((first.interface_id, Metric.IN_BPS),
                                      (first.device_id, Metric.RTT_MEDIAN_US))
            for b in back.rollups.read(subject, east, metric, SPAN, limit=12)
        ] == buckets  # fmt: skip
        gap = back.history.downsampled_series(first.interface_id, east, Metric.IN_BPS, GAP)
        assert {(p.value, p.minimum, p.maximum) for p in gap.points} == {(None, None, None)}


def test_bak_t02_state_002_current_state_and_rankings_come_from_the_restored_observations(
    store: SqliteTelemetryStore, samples: Fleet
) -> None:
    """BAK-T02, STATE-002, E.28: state is read from the rows; the projection builds again.

    Args:
        store: The telemetry database.
        samples: Interface samples and their collectors.

    Returns:
        None

    Raises:
        None
    """
    rows, collectors = samples
    first, east = rows[0], collectors[0]
    backend = SqliteTelemetry(store)
    write_all(backend, rows)
    write(backend, device_rows(first.device_id, east))
    assert RankingProjector(backend.ranking_projection).run_pass(NOW).projected > 0
    before = current(backend, first)
    after = [s.icmp(first.device_id, east, NOW),
             s.sample(first.device_id, first.interface_id, east, NOW)]  # fmt: skip
    with closing(restored(store, after)) as reopened:
        back = SqliteTelemetry(reopened)
        device, iface = current(back, first)
        assert (device, iface) == before
        assert device.age == NOW - (T0 + 179 * MINUTE)  # the evidence's age, not the restore's
        assert iface.observation == max((o for o in rows if o.interface_id == first.interface_id),
                                        key=lambda o: o.timestamp)  # fmt: skip
        rebuilt = RankingProjector(back.ranking_projection).run_pass(NOW)
        assert (rebuilt.forgot, rebuilt.remaining) == (rebuilt.projected, 0)
        assert rebuilt.projected > 0
        assert scans(back, collectors) == [
            expected(rows, c, w) for c in collectors for w in WINDOWS
        ]
        write(back, after)  # collection goes on, and the state follows the new rows
        assert {state.age for state in current(back, first)} == {timedelta(0)}
