"""The ports of many devices in one read: the same states as one by one (E.61 #25, STATE-001).

Dependencies:
    pytest; vakr.adapters.sqlite.telemetry; telemetry_testkit.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/telemetry/test_port_states.py
"""

import random
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

import pytest

from tests.contract import contract_samples as s
from tests.unit.adapters.sqlite.telemetry.telemetry_testkit import at, open_store, write
from vakr.adapters.sqlite.telemetry import SqliteTelemetry, SqliteTelemetryStore
from vakr.adapters.sqlite.telemetry.layout import DISCARD_COLUMNS
from vakr.domain.ids import CollectorId, DeviceId, InterfaceId, new_id
from vakr.domain.observations import Observation
from vakr.domain.quality import Quality


@pytest.fixture
def store(tmp_path: Path) -> Iterator[SqliteTelemetryStore]:
    """Open a fresh telemetry store and close it afterwards.

    Args:
        tmp_path: Directory for the file.

    Returns:
        Iterator[SqliteTelemetryStore]: Yields the store.

    Raises:
        None
    """
    found = open_store(tmp_path)
    yield found
    found.close()


def _polls(rnd: random.Random, ports: dict[DeviceId, list[InterfaceId]], cols: list[CollectorId],
           times: list[datetime]) -> list[Observation]:  # fmt: skip
    """Make polls of some devices, each with samples of some of its ports.

    Args:
        rnd: The source of the choices.
        ports: The ports of each device.
        cols: The collectors.
        times: The times to choose from: few, so that many samples have one time.

    Returns:
        list[Observation]: The records; a few samples are of a poll that is not stored.

    Raises:
        None
    """
    out: list[Observation] = []
    for device, mine in ports.items():
        for _ in range(rnd.randrange(4)):
            col, when = rnd.choice(cols), rnd.choice(times)
            poll = s.poll(device, col, when, effective_interval_s=rnd.choice((60, 120, 300)))
            if rnd.random() < 0.8:
                out.append(poll)
            for port in rnd.sample(mine, rnd.randrange(len(mine) + 1)):
                skipped = Quality.NOT_ATTEMPTED if rnd.random() < 0.2 else Quality.NONE
                out.append(s.sample(device, port, col, when, poll_id=poll.poll_id,
                                    quality=skipped))  # fmt: skip
    return out


@pytest.mark.parametrize("built", [False, True], ids=["samples", "rows"])
@pytest.mark.parametrize("seed", range(6))
def test_e61_25_ports_across_staging_and_day_tables(
    store: SqliteTelemetryStore, seed: int, built: bool
) -> None:
    """E.61 #25, STATE-003, DB-005, E.57 #7: wherever the newest sample is, and in an old table.

    The first day table is one from before the dropped packets: it has no columns for them.

    Args:
        store: The store.
        seed: Seed of the random polls.
        built: Whether the rows of the newest samples say where to look (E.69).

    Returns:
        None

    Raises:
        None
    """
    rnd = random.Random(seed)  # noqa: S311 - test data, not a secret
    backend, cols = SqliteTelemetry(store), [new_id(CollectorId) for _ in range(2)]
    if built:
        backend.build_newest()
    ports = {s.device().id: [new_id(InterfaceId) for _ in range(rnd.randrange(1, 7))]
             for _ in range(20)}  # fmt: skip
    for day in (0, 1, 2):
        write(backend, _polls(rnd, ports, cols, [at(day, 12), at(day, 13)]))
    backend.maintain(at(3))
    write(backend, _polls(rnd, ports, cols, [at(3, 0, 2), at(3, 0, 9), at(3, 0, 10)]))
    with store.writing() as conn:
        table = conn.execute("SELECT MIN(table_name) FROM partition_catalog "
                             "WHERE family = 'obs_iface'").fetchone()[0]  # fmt: skip
        for column in DISCARD_COLUMNS:
            conn.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
        conn.execute("UPDATE partition_catalog SET has_discards = NULL WHERE table_name = ?",
                     (table,))  # fmt: skip
    now, every = at(3, 1), [i for mine in ports.values() for i in mine]
    for col in cols:
        alone = {i: backend.current.interface_state(i, col, now=now) for i in every}
        expected = {i: state for i, state in alone.items() if state is not None}
        assert backend.current.interface_states_of(ports, col, now=now, most=100) == expected
        assert expected
        for most in (0, 1, 3):
            having = [
                sorted((i for i in mine if i in expected), key=str) for mine in ports.values()
            ]
            kept = {i for mine in having for i in mine[:most]}
            asked = {d: mine[::2] for d, mine in ports.items()}
            found = backend.current.interface_states_of(asked, col, now=now, most=most)
            wanted = {i for mine in asked.values() for i in mine} & kept
            assert found == {i: expected[i] for i in wanted}
            rates = {i: (x.observation.in_bps, x.observation.out_bps) for i, x in found.items()}
            assert backend.current.interface_rates_of(asked, col, most=most) == rates  # E.66 #1
