"""The rates of the newest samples, and the damage that their read must not hide (E.66 #2).

SQLite checks a sample while it reads the two rates of it. These tests damage each column in
turn, and compare the answer with the read that decodes the whole sample.

Dependencies:
    pytest; vakr.adapters.sqlite.telemetry; telemetry_testkit.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/telemetry/test_port_rates.py
"""

# SQL text interpolates the names of columns and tables only.
# ruff: noqa: S608

import math
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.contract import contract_samples as s
from tests.unit.adapters.sqlite.telemetry.telemetry_testkit import at, open_store, write
from vakr.adapters.sqlite.telemetry import SqliteTelemetry, SqliteTelemetryStore, port_states
from vakr.adapters.sqlite.telemetry.layout import COLUMNS, KEY_COLUMNS
from vakr.domain.enums import BaselineState, CounterFamily, IfAdminStatus, IfOperStatus
from vakr.domain.errors import StorageError
from vakr.domain.ids import CollectorId, InterfaceId, new_id
from vakr.domain.observations import InterfaceObservation
from vakr.domain.quality import Quality

EAST = new_id(CollectorId)
DEVICE = s.device().id
GOOD, BAD = new_id(InterfaceId), new_id(InterfaceId)
_FULL = {f"{way}_{name}": 1.5 for way in ("in", "out")
         for name in ("pps", "error_rate", "discard_rate")} | {
         f"{way}_{name}": 3 for way in ("in", "out")
         for name in ("packets", "errors", "discards", "error_delta", "discard_delta")} | {
         "admin_status": IfAdminStatus.UP, "oper_status": IfOperStatus.UP,
         "counter_discontinuity_ticks": 5}  # fmt: skip
"""Every field that a sample may lack and that ``contract_samples.sample`` leaves out."""

_NUMBERS = (None, -5, 0, 1, 2, 3, 4, 8, 1 << 32, (1 << 63) - 1)
_REALS = (None, -1.0, 0.0, math.inf)
_BLOBS = (b"", b"short", b"x" * 17)
_TIMES = (253_402_300_800_000_000, 1 << 60)
"""The first microsecond after the year 9999, and a later one: no date holds them."""


def _values(column: str) -> tuple[Any, ...]:
    """Return what to write into a column: damage, and values that are only unusual.

    Args:
        column: A column of ``obs_iface``.

    Returns:
        tuple[Any, ...]: The values.

    Raises:
        None
    """
    if column.endswith("_uuid"):
        return _BLOBS
    if column == "ts_us":
        return _TIMES
    return _REALS if column.endswith(("_bps", "_pps", "_rate")) else _NUMBERS


@pytest.fixture
def store(tmp_path: Path) -> Iterator[SqliteTelemetryStore]:
    """Open a store with two sound samples of one device, in staging.

    Args:
        tmp_path: Directory for the file.

    Returns:
        Iterator[SqliteTelemetryStore]: Yields the store.

    Raises:
        None
    """
    found = open_store(tmp_path)
    write(SqliteTelemetry(found), [_sample(GOOD), _sample(BAD)])
    yield found
    found.close()


def _sample(port: InterfaceId, **fields: Any) -> InterfaceObservation:
    """Build a sample with a value in every field.

    Args:
        port: The port.
        **fields: Field values to replace.

    Returns:
        InterfaceObservation: The sample.

    Raises:
        None
    """
    return s.sample(DEVICE, port, EAST, at(0, 12), **_FULL | fields)


def _both(store: SqliteTelemetryStore) -> tuple[Any, Any]:
    """Read the ports in both ways.

    Args:
        store: The store.

    Returns:
        tuple: The rates taken from the whole samples, and the rates read alone; for a read
        that failed, its message.

    Raises:
        None
    """
    current, ports = SqliteTelemetry(store).current, {DEVICE: [GOOD, BAD]}
    found: list[Any] = []
    try:
        states = current.interface_states_of(ports, EAST, now=at(1), most=100)
        found.append({i: (x.observation.in_bps, x.observation.out_bps)
                      for i, x in states.items()})  # fmt: skip
    except StorageError as exc:
        found.append(str(exc))
    try:
        found.append(current.interface_rates_of(ports, EAST, most=100))
    except StorageError as exc:
        found.append(str(exc))
    return found[0], found[1]


@pytest.mark.parametrize("moved", [False, True], ids=["staging", "day table"])
@pytest.mark.parametrize("family", [None, *CounterFamily])
@pytest.mark.parametrize("baseline", BaselineState)
def test_e66_damage_in_any_column_gives_the_reason_of_the_whole_sample(
    store: SqliteTelemetryStore, baseline: BaselineState, family: CounterFamily | None, moved: bool
) -> None:
    """E.66 #2, RATE-004, invariants 1, 2 and 5: no damaged value is hidden, and none invented.

    Args:
        store: The store.
        baseline: The baseline state of the port that is damaged.
        family: Its counter width.
        moved: Whether the samples are in a day table.

    Returns:
        None

    Raises:
        None
    """
    code = {BaselineState.VALID: 1, BaselineState.NO_BASELINE: 2, BaselineState.INVALIDATED: 3}
    width = None if family is None else {CounterFamily.HC64: 1, CounterFamily.LEGACY32: 2}[family]
    derived = [c for c in COLUMNS["obs_iface"]
               if c.endswith(("_bps", "_pps", "_rate", "_delta"))]  # fmt: skip
    if moved:
        SqliteTelemetry(store).maintain(at(3))
    failed = 0
    with store.writing() as conn:
        table = conn.execute("SELECT table_name FROM partition_catalog WHERE family = 'obs_iface'"
                             ).fetchone()[0] if moved else "obs_iface_hot"  # fmt: skip
        key = conn.execute("SELECT interface_key FROM dict_interface WHERE interface_uuid = ?",
                           (BAD.bytes,)).fetchone()[0]  # fmt: skip
        sets = "baseline_state = ?, counter_family = ?, in_octets = 9"
        if baseline is not BaselineState.VALID:
            sets += "".join(f", {c} = NULL" for c in derived)
        conn.execute(f"UPDATE {table} SET {sets} WHERE series_key = ?",
                     (code[baseline], width, key))  # fmt: skip
        row = conn.execute(f"SELECT * FROM {table} WHERE series_key = ?", (key,)).fetchone()
        names = [c[1] for c in conn.execute(f"PRAGMA table_info({table})")]
    required = {"device_key", "ifindex_observed", "baseline_state", "quality_flags"}
    for column in [c for c in names if c not in {"collector_key", "series_key"}]:
        extra = tuple(int(q) for q in Quality) if column == "quality_flags" else ()
        for value in (*_values(column), *extra):
            if value is None and column in required:
                continue
            with store.writing() as conn:
                conn.execute(f"UPDATE {table} SET {column} = ? WHERE series_key = ?", (value, key))
            whole, alone = _both(store)
            assert alone == whole, (column, value)
            failed += isinstance(whole, str)
            with store.writing() as conn:
                conn.execute(f"UPDATE {table} SET {column} = ? WHERE series_key = ?",
                             (row[names.index(column)], key))  # fmt: skip
    assert failed > 30
    assert isinstance(_both(store)[1], dict)


def test_e66_a_value_of_another_type_is_damage(store: SqliteTelemetryStore) -> None:
    """E.66 #2: text or a blob for a number, and a fraction for a whole number.

    SQLite refuses these in a strict table, so only a damaged file has them.

    Args:
        store: The store.

    Returns:
        None

    Raises:
        None
    """
    with store.writing() as conn:
        (ddl,) = conn.execute(
            "SELECT sql FROM sqlite_schema WHERE name = 'obs_iface_hot'"
        ).fetchone()
        listed = ", ".join((*KEY_COLUMNS, *COLUMNS["obs_iface"]))
        conn.execute("ALTER TABLE obs_iface_hot RENAME TO strict_rows")
        conn.execute(ddl.replace("STRICT, ", ""))
        conn.execute(f"INSERT INTO obs_iface_hot ({listed}) SELECT {listed} FROM strict_rows")
        key = conn.execute("SELECT interface_key FROM dict_interface WHERE interface_uuid = ?",
                           (BAD.bytes,)).fetchone()[0]  # fmt: skip
    assert isinstance(_both(store)[1], dict)
    for column in ("poll_uuid", *COLUMNS["obs_iface"]):
        for value in ("text", b"blob", 1.5, 2):
            with store.writing() as conn:
                (old,) = conn.execute(f"SELECT {column} FROM obs_iface_hot WHERE series_key = ?",
                                      (key,)).fetchone()  # fmt: skip
                conn.execute(f"UPDATE obs_iface_hot SET {column} = ? WHERE series_key = ?",
                             (value, key))  # fmt: skip
            whole, alone = _both(store)
            assert alone == whole, (column, value)
            with store.writing() as conn:
                conn.execute(f"UPDATE obs_iface_hot SET {column} = ? WHERE series_key = ?",
                             (old, key))  # fmt: skip


def test_e66_a_sound_sample_is_not_decoded(
    store: SqliteTelemetryStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.66 #2, 12.9: the largest counters, a skipped field and a lost baseline are no damage.

    Args:
        store: The store.
        monkeypatch: Refuses to decode a sample.

    Returns:
        None

    Raises:
        None
    """
    other, mine = s.device().id, [new_id(InterfaceId) for _ in range(4)]
    empty = dict.fromkeys((*_FULL, "in_octets", "out_octets", "in_bps", "out_bps",
                           "sample_elapsed_us", "counter_family"))  # fmt: skip
    write(SqliteTelemetry(store), [
        s.sample(other, port, EAST, at(0, 12), **_FULL | fields)
        for port, fields in zip(mine, (
            {"in_octets": (1 << 64) - 1, "out_errors": (1 << 64) - 1},
            {"in_octets": (1 << 32) - 1, "out_octets": 0, "counter_family": CounterFamily.LEGACY32},
            empty,
            empty | {"baseline_state": BaselineState.INVALIDATED,
                     "quality": Quality.BASELINE_GAP | Quality.RETRIED},
        ), strict=True)
    ])  # fmt: skip
    ports = {DEVICE: [GOOD, BAD], other: mine}
    monkeypatch.setattr(port_states, "decoder", lambda *_: pytest.fail)
    assert len(SqliteTelemetry(store).current.interface_rates_of(ports, EAST, most=100)) == 6
