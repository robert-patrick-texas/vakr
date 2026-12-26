"""Each read of the rows compares the marks, with a judge that does not ask them (E.69 #3).

``test_port_newest`` judges with the read of the samples, and reaches it by switching off the
check of the marks. So it cannot see a read that leaves out that check. Here a build on a copy of
the file is the judge, and each read is asked by itself.

Requirement IDs: E.14 (an older release), UI-004, UI-006, MPOS-004, MPOS-005.

Dependencies:
    pytest; vakr.adapters.sqlite.telemetry; telemetry_testkit.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/telemetry/test_port_newest_marks.py
"""

import sqlite3
from contextlib import closing
from datetime import timedelta
from pathlib import Path

import pytest

from tests.contract import contract_samples as s
from tests.unit.adapters.sqlite.telemetry.telemetry_testkit import (
    at,
    open_store,
    release_at,
    rows_unknown,
    write,
)
from vakr.adapters.sqlite.telemetry import SqliteTelemetry, SqliteTelemetryStore
from vakr.adapters.sqlite.telemetry.port_newest import marks_right
from vakr.adapters.sqlite.telemetry.replication_log import purge_log
from vakr.domain.ids import CollectorId, InterfaceId, new_id
from vakr.domain.series import TimeWindow

NOW = at(0, 12)
DEVICE, PORT = s.device().id, new_id(InterfaceId)
EAST, WEST = new_id(CollectorId), new_id(CollectorId)
READS = {
    "states": lambda b: [b.current.interface_states_of({DEVICE: [PORT]}, c, now=NOW, most=9)
                         for c in (EAST, WEST)],
    "rates": lambda b: [b.current.interface_rates_of({DEVICE: [PORT]}, c, most=9)
                        for c in (EAST, WEST)],
    "traffic": lambda b: b.changes.last_traffic([EAST, WEST], [PORT],
                                                TimeWindow(at(-2), NOW + s.MINUTE)),
}  # fmt: skip


@pytest.mark.parametrize("read", READS)
@pytest.mark.parametrize("wrote", ["own", "partner", "rewound"])
def test_e69_3_each_read_after_an_older_release(tmp_path: Path, read: str, wrote: str) -> None:
    """E.69 #3, E.14: each of the three reads says what a build on a copy of the file says.

    Args:
        tmp_path: Directory for the files.
        read: The read.
        wrote: What the older release wrote: its own sample, a partner's, or a partner's again
            from the start of its log up to the same number.

    Returns:
        None

    Raises:
        None
    """
    store = open_store(tmp_path)
    backend = SqliteTelemetry(store)
    backend.build_newest()
    before = NOW - timedelta(minutes=5)
    write(backend, [s.sample(DEVICE, PORT, EAST, before, in_bps=1.0)])
    backend.writer.write_replicated(WEST, [s.sample(DEVICE, PORT, WEST, before, in_bps=1.0)], 7)
    old = SqliteTelemetryStore(store.path, family=release_at(7))
    older = SqliteTelemetry(old)
    with rows_unknown():
        if wrote == "own":
            write(older, [s.sample(DEVICE, PORT, EAST, NOW, in_bps=9.0)])
        else:
            if wrote == "rewound":
                older.writer.rewind(WEST)
            older.writer.write_replicated(
                WEST, [s.sample(DEVICE, PORT, WEST, NOW, in_bps=9.0)], 7 + (wrote == "partner")
            )
    old.close()
    copy = tmp_path / "copy.db"
    with closing(sqlite3.connect(store.path)) as conn:
        conn.execute("VACUUM INTO ?", (str(copy),))
    judge = SqliteTelemetryStore(copy)
    SqliteTelemetry(judge).build_newest()
    got, want = READS[read](backend), READS[read](SqliteTelemetry(judge))
    judge.close()
    store.close()
    assert got == want


def test_e69_3_the_marks_stay_right_when_retention_empties_the_log(tmp_path: Path) -> None:
    """E.69 #3, MPOS-005: the number of the log stays when its last entry goes.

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
    write(backend, [s.sample(DEVICE, PORT, EAST, NOW)])
    with store.writing() as conn:
        assert purge_log(conn, 1 << 62) == 1
        assert conn.execute("SELECT count(*) FROM repl_log").fetchone() == (0,)
    with store.reading() as conn:
        assert marks_right(conn)
    store.close()
