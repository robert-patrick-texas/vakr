"""The row of each port's newest sample against the read of the samples, its judge (E.69).

Requirement IDs: UI-004, UI-006, DASH-010, 12.9 (what the rows are for), DB-005 (ties), STATE-004
(collectors apart), E.14 (an older release), MPOS-004 (a partner's page), RET-001 (retention),
invariants 1 and 2.

Dependencies:
    pytest, random; vakr.adapters.sqlite.telemetry; telemetry_testkit.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/telemetry/test_port_newest.py
"""

import random
import sqlite3
from collections.abc import Callable, Iterator, Sequence
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch
from uuid import UUID

import pytest

from tests.contract import contract_samples as s
from tests.unit.adapters.sqlite.telemetry.telemetry_testkit import (
    at,
    bucket,
    open_store,
    raw,
    release_at,
    rows_unknown,
    write,
)
from vakr.adapters.sqlite.telemetry import (
    SqliteTelemetry,
    SqliteTelemetryStore,
    port_newest,
    port_newest_reads,
)
from vakr.domain.errors import StorageError
from vakr.domain.ids import CollectorId, InterfaceId, ObservationId, new_id
from vakr.domain.observations import Observation
from vakr.domain.quality import Quality
from vakr.domain.series import Metric, TimeWindow
from vakr.ports.telemetry.results import RetentionPolicy

EAST, WEST = new_id(CollectorId), new_id(CollectorId)
POLICY = RetentionPolicy(native=timedelta(days=2), rollup=timedelta(days=400))
RATES = (None, 0.0, 5.0)
FUTURE = at(400)
"""What a clock that is far ahead gives."""


@pytest.fixture
def store(tmp_path: Path) -> Iterator[SqliteTelemetryStore]:
    """Open a store that keeps two days, with the rows built as at a collector's first start.

    Args:
        tmp_path: Directory for the file.

    Returns:
        Iterator[SqliteTelemetryStore]: Yields the store.

    Raises:
        None
    """
    found = open_store(tmp_path, POLICY)
    assert SqliteTelemetry(found).build_newest() == 0
    yield found
    found.close()


class _Net:
    """Some ports of three devices, what was written of them, and the reads."""

    def __init__(self, store: SqliteTelemetryStore, seed: int) -> None:
        """Start with no sample.

        Args:
            store: The store.
            seed: Seed of the choices.

        Returns:
            None

        Raises:
            None
        """
        self.store, self.backend = store, SqliteTelemetry(store)
        self.rnd = random.Random(seed)  # noqa: S311 - test data, not a secret
        self.ports = {s.device().id: [new_id(InterfaceId) for _ in range(4)] for _ in range(3)}
        self.now, self.cursor = at(0, 12), 0
        self.sent: dict[CollectorId, list[Observation]] = {EAST: [], WEST: []}

    def batch(self, col: CollectorId, when: Sequence[datetime] = ()) -> list[Observation]:
        """Make samples of some ports, and repeat some that were sent before.

        Args:
            col: The collector.
            when: Times to choose from; without any, now, late, and rarely in the future.

        Returns:
            list[Observation]: In random order.

        Raises:
            None
        """
        rnd, out = self.rnd, []
        times = when or (self.now, self.now, self.now - s.MINUTE, self.now - timedelta(minutes=9),
                         self.now - timedelta(hours=rnd.randrange(60)))  # fmt: skip
        for device, mine in self.ports.items():
            for port in rnd.sample(mine, rnd.randrange(len(mine) + 1)):
                at_us = FUTURE if not when and rnd.random() < 0.02 else rnd.choice(times)
                made = Quality.NOT_ATTEMPTED if rnd.random() < 0.2 else Quality.NONE
                rates = {"in_bps": rnd.choice(RATES), "out_bps": rnd.choice(RATES)}
                name = ObservationId(UUID(int=rnd.getrandbits(128)))  # the larger one can be first
                out.append(s.sample(device, port, col, at_us, observation_id=name, quality=made,
                                    **rates))  # fmt: skip
        again = rnd.sample(self.sent[col], min(3, len(self.sent[col])))
        self.sent[col] += out
        out += again
        rnd.shuffle(out)
        return out

    def step(self) -> str:
        """Do one thing that a collector does.

        Args:
            None

        Returns:
            str: What it was.

        Raises:
            None
        """
        self.now += timedelta(minutes=self.rnd.choice((0, 0, 1, 1, 5, 200)))
        kind = self.rnd.choice(("local", "local", "partner", "move", "retention", "rewind"))
        if kind == "local":
            write(self.backend, self.batch(EAST))
        elif kind == "partner":
            self.cursor += 7
            self.backend.writer.write_replicated(WEST, self.batch(WEST), self.cursor)
        elif kind == "move":
            self.backend.maintain(self.now)
        elif kind == "retention":
            covered = s.T0 + (self.now - s.T0) // s.MINUTE // 15 * 15 * s.MINUTE
            some = next(iter(self.ports.values()))[0]
            self.backend.rollups.write([bucket(some, EAST, Metric.IN_BPS, covered, 1.0)])
            self.backend.retention.apply(self.now)
        else:
            self.backend.writer.rewind(WEST)
            self.cursor = 0
        return kind

    def answers(self) -> list[Any]:
        """Ask the three reads for everything.

        Args:
            None

        Returns:
            list[Any]: The answers.

        Raises:
            None
        """
        every = [i for mine in self.ports.values() for i in mine]
        out: list[Any] = []
        for col in (EAST, WEST):
            for most in (2, 100):
                current = self.backend.current
                out.append(current.interface_states_of(self.ports, col, now=self.now, most=most))
                out.append(current.interface_rates_of(self.ports, col, most=most))
        for cols in ([EAST], [EAST, WEST]):
            for start, end in ((at(-9), self.now + s.MINUTE), (self.now - 9 * s.MINUTE, self.now),
                               (at(-9), FUTURE + s.MINUTE)):  # fmt: skip
                window = TimeWindow(start, end)
                out.append(self.backend.changes.last_traffic(cols, every, window))
        return out


def _judged(net: _Net) -> list[Any]:
    """Return the answers of the read of the samples, which knows no row.

    Args:
        net: The ports.

    Returns:
        list[Any]: The answers.

    Raises:
        None
    """
    with patch.object(port_newest_reads, "marks_right", return_value=False):
        return net.answers()


def _from_rows(net: _Net) -> list[Any]:
    """Return the answers, and refuse a look through the samples for all that a row can say.

    Args:
        net: The ports.

    Returns:
        list[Any]: The answers.

    Raises:
        AssertionError: If a read goes through the samples.
    """
    real = port_newest_reads.newest_values

    def only_the_future(conn: Any, family: str, keys: Any, *args: Any) -> Any:
        """Allow the look for a port with traffic after the window, and no other one.

        Args:
            conn: The connection.
            family: The family.
            keys: The ports.
            *args: The rest.

        Returns:
            Any: What the read gives.

        Raises:
            AssertionError: For a port whose row could say it.
        """
        asked = conn.execute("SELECT series_key FROM port_newest GROUP BY series_key "
                             "HAVING MAX(traffic_us) >= ?", (args[1][1],))  # fmt: skip
        assert set(keys) <= {k for (k,) in asked}
        return real(conn, family, keys, *args)

    with (patch.object(port_newest_reads, "newest_rows", side_effect=AssertionError),
          patch.object(port_newest_reads, "newest_values", only_the_future)):  # fmt: skip
        return net.answers()


def _rows(store: SqliteTelemetryStore) -> list[tuple[Any, ...]]:
    """Return the rows and the marks as they are on disk.

    Args:
        store: The store.

    Returns:
        list[tuple[Any, ...]]: All of them.

    Raises:
        None
    """
    return [*raw(store.path, "SELECT * FROM port_newest"),
            *raw(store.path, "SELECT * FROM port_newest_mark")]  # fmt: skip


@pytest.mark.parametrize("seed", range(12))
def test_e69_the_rows_say_what_the_samples_say(store: SqliteTelemetryStore, seed: int) -> None:
    """E.69, DB-005, STATE-004, invariants 1 and 2: after each batch, move, page and expiry.

    Args:
        store: The store.
        seed: Seed of the random steps.

    Returns:
        None

    Raises:
        None
    """
    net, done = _Net(store, seed), set()
    for _ in range(25):
        done.add(net.step())
        assert _from_rows(net) == _judged(net), done
    kept = _rows(store)
    net.backend.build_newest()
    assert _from_rows(net) == _judged(net)
    built = _rows(store)
    horizon = raw(store.path, "SELECT value FROM telemetry_state WHERE name = 'native_horizon_us'")
    if not horizon:  # a build leaves out what is older than the horizon, and a batch does not
        assert built == kept
    assert built


@pytest.mark.parametrize("wrote", ["new samples", "late samples", "a partner's page", "a move"])
def test_e69_the_reads_stay_right_after_an_older_release(
    store: SqliteTelemetryStore, wrote: str
) -> None:
    """E.69, E.14, MPOS-004: samples that the rows do not know send the reads to the samples.

    Args:
        store: The store.
        wrote: What the older release did, and nothing else.

    Returns:
        None

    Raises:
        None
    """
    net = _Net(store, 5)
    for _ in range(3):
        write(net.backend, net.batch(EAST))
        net.cursor += 7
        net.backend.writer.write_replicated(WEST, net.batch(WEST), net.cursor)
        net.now += s.MINUTE
    port, device = next((mine[0], device) for device, mine in net.ports.items())
    rows = _rows(store)
    old = SqliteTelemetryStore(store.path, family=release_at(7))
    older, late = SqliteTelemetry(old), net.now - timedelta(minutes=30)
    work: dict[str, Callable[[], object]] = {
        "new samples": lambda: write(older, [s.sample(device, port, EAST, net.now, in_bps=9.0)]),
        # The newest sample stays, and the last traffic does not.
        "late samples": lambda: write(older, net.batch(EAST, [late])),
        "a partner's page": lambda: older.writer.write_replicated(
            WEST, [s.sample(device, port, WEST, net.now, in_bps=9.0)], net.cursor + 1),
        "a move": lambda: older.maintain(net.now + timedelta(hours=1)),
    }  # fmt: skip
    with rows_unknown():
        work[wrote]()
    old.close()
    assert _rows(store) == rows  # it knows neither the rows nor the marks
    assert net.answers() == _judged(net)
    with pytest.raises(AssertionError):
        _from_rows(net)
    write(net.backend, net.batch(EAST))  # this release again, before its build
    assert _rows(store) == rows
    assert net.answers() == _judged(net)
    net.backend.build_newest()
    assert _from_rows(net) == _judged(net)
    write(net.backend, net.batch(EAST))
    assert _from_rows(net) == _judged(net)


def test_e69_a_build_that_stops_half_way_changes_nothing(store: SqliteTelemetryStore) -> None:
    """E.69: the rows and the marks are those of before, and the next build makes them right.

    Args:
        store: The store.

    Returns:
        None

    Raises:
        None
    """
    net = _Net(store, 1)
    write(net.backend, net.batch(EAST))
    with rows_unknown():
        net.backend.writer.write_replicated(WEST, net.batch(WEST), 7)
    before, real = _rows(store), port_newest.newest_values
    broken = sqlite3.OperationalError("disk I/O error")
    # The first collector's rows are in the table when the second one's cannot be read.
    with (patch.object(port_newest, "newest_values", side_effect=[{}, broken]),
          pytest.raises(StorageError)):  # fmt: skip
        net.backend.build_newest()
    assert _rows(store) == before
    assert net.answers() == _judged(net)
    with patch.object(port_newest, "newest_values", real):
        assert net.backend.build_newest() > 0
    assert _from_rows(net) == _judged(net)


def test_e69_a_batch_that_fails_leaves_the_rows_as_they_were(store: SqliteTelemetryStore) -> None:
    """E.69, STORE-010: the rows and the samples are of one transaction.

    Args:
        store: The store.

    Returns:
        None

    Raises:
        None
    """
    net = _Net(store, 2)
    write(net.backend, net.batch(EAST))
    before = _rows(store)
    broken = sqlite3.OperationalError("disk I/O error")
    with (patch("vakr.adapters.sqlite.telemetry.writer.log_rows", side_effect=broken),
          pytest.raises(StorageError)):  # fmt: skip
        write(net.backend, net.batch(EAST))
    assert _rows(store) == before
    assert _from_rows(net) == _judged(net)


def test_e69_a_late_sample_can_be_the_last_with_traffic(store: SqliteTelemetryStore) -> None:
    """E.69, DB-005: it does not replace the newest one; of two with one time the larger ID does.

    Args:
        store: The store.

    Returns:
        None

    Raises:
        None
    """
    net = _Net(store, 3)
    device, port = next((d, mine[0]) for d, mine in net.ports.items())
    idle = [s.sample(device, port, EAST, net.now, in_bps=0.0, out_bps=b) for b in (None, 0.0)]
    late = s.sample(device, port, EAST, net.now - s.MINUTE)
    for rows in (idle[1:], [late], idle[:1]):
        write(net.backend, rows)
    newest = max(idle, key=lambda o: o.observation_id.bytes)
    ((ts, uuid, inbound, outbound, traffic),) = raw(
        store.path, "SELECT ts_us, observation_uuid, in_bps, out_bps, traffic_us FROM port_newest"
    )
    assert (uuid, inbound, outbound) == (newest.observation_id.bytes, 0.0, newest.out_bps)
    assert ts - traffic == 60_000_000
    assert _from_rows(net) == _judged(net)


def test_e69_a_sample_that_is_not_where_its_row_says(store: SqliteTelemetryStore) -> None:
    """E.69, invariant 2: the read of the samples decides, and no port is lost in silence.

    Args:
        store: The store.

    Returns:
        None

    Raises:
        None
    """
    net = _Net(store, 4)
    device, (one, two, *_) = next(iter(net.ports.items()))
    write(net.backend, [s.sample(device, port, EAST, net.now - n * s.MINUTE, in_bps=float(n))
                        for port in (one, two) for n in (0, 1)])  # fmt: skip
    with store.writing() as conn:
        conn.execute("DELETE FROM obs_iface_hot WHERE series_key = 1 AND in_bps = 0.0")
    found = net.backend.current.interface_states_of({device: [one, two]}, EAST, now=net.now, most=9)
    assert sorted(x.observation.in_bps or 0.0 for x in found.values()) == [0.0, 1.0]


def test_e69_a_poll_that_was_not_made_has_no_row(store: SqliteTelemetryStore) -> None:
    """E.69, invariant 2: neither its rates nor its traffic count.

    Args:
        store: The store.

    Returns:
        None

    Raises:
        None
    """
    net = _Net(store, 6)
    device, port = next((d, mine[0]) for d, mine in net.ports.items())
    write(net.backend, [s.sample(device, port, EAST, net.now, quality=Quality.NOT_ATTEMPTED)])
    assert raw(store.path, "SELECT * FROM port_newest") == []
    window = TimeWindow(at(0), at(1))
    assert net.backend.changes.last_traffic([EAST], [port], window) == {}
    assert _from_rows(net) == _judged(net)
