"""The rows of the newest samples with more ports than one statement names, and a lost day table.

Requirement IDs: E.69 (both ways give the same answer), UI-006, E.29, invariant 2.

Dependencies:
    pytest; vakr.adapters.sqlite.telemetry; telemetry_testkit.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/telemetry/test_port_newest_many.py
"""

from datetime import timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch

from tests.contract import contract_samples as s
from tests.unit.adapters.sqlite.telemetry.telemetry_testkit import at, open_store, write
from vakr.adapters.sqlite.telemetry import SqliteTelemetry, port_newest_reads
from vakr.adapters.sqlite.telemetry.staged import CHUNK
from vakr.domain.ids import CollectorId, InterfaceId, new_id
from vakr.domain.series import TimeWindow

EAST = new_id(CollectorId)


def _twice(ask: Any) -> tuple[Any, Any]:
    """Ask once with the rows, and once through the samples.

    Args:
        ask: The reads.

    Returns:
        tuple[Any, Any]: Both answers.

    Raises:
        None
    """
    from_rows = ask()
    with patch.object(port_newest_reads, "marks_right", return_value=False):
        return from_rows, ask()


def test_e69_ports_that_were_not_asked_for_stay_out(tmp_path: Path) -> None:
    """E.69, E.29: over CHUNK ports the statement names none, and other ports have rows too.

    Args:
        tmp_path: Directory for the file.

    Returns:
        None

    Raises:
        None
    """
    store = open_store(tmp_path)
    backend = SqliteTelemetry(store)
    backend.build_newest()
    ports = {s.device().id: [new_id(InterfaceId) for _ in range(n)] for n in (CHUNK, 60, 20)}
    write(backend, [s.sample(dev, port, EAST, at(0, 1)) for dev, mine in ports.items()
                    for port in mine])  # fmt: skip
    large, small, _other = ports
    asked = {large: ports[large], small: ports[small][:30]}
    every = [port for mine in asked.values() for port in mine]
    assert len(every) > CHUNK
    rows, samples = _twice(lambda: (
        backend.current.interface_rates_of(asked, EAST, most=100),
        backend.current.interface_states_of(asked, EAST, now=at(0, 1), most=100),
        backend.changes.last_traffic([EAST], every, TimeWindow(at(0), at(1))),
    ))  # fmt: skip
    store.close()
    assert rows == samples
    assert [len(answer) for answer in rows] == [130, 130, CHUNK + 30]


def test_e69_a_lost_day_table_gives_the_answer_of_the_samples(tmp_path: Path) -> None:
    """E.69, invariant 2: a row that names a day without a table sends the read to the samples.

    Args:
        tmp_path: Directory for the file.

    Returns:
        None

    Raises:
        None
    """
    store = open_store(tmp_path)
    backend = SqliteTelemetry(store)
    backend.build_newest()
    device, port = s.device().id, new_id(InterfaceId)
    write(backend, [s.sample(device, port, EAST, at(day, 1)) for day in (0, 1)])
    backend.maintain(at(2))
    with store.writing() as conn:
        name = f"obs_iface_d{at(1):%Y%m%d}"
        conn.execute(f"DROP TABLE {name}")
        conn.execute("DELETE FROM partition_catalog WHERE table_name = ?", (name,))
    rows, samples = _twice(
        lambda: backend.current.interface_states_of({device: [port]}, EAST, now=at(2), most=9)
    )
    store.close()
    assert rows == samples
    assert rows[port].observation.timestamp == at(0, 1)
    assert at(1, 1) - at(0, 1) == timedelta(days=1)
