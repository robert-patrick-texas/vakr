"""Dropped packets in the rows, the errors graph, its export, and the ranking (E.57 #13 to #15).

A drop is never added to an error, never moves a rank, and never reads as 0
when nobody counted it.

Dependencies:
    pytest; tests.unit.query.history_testkit.

Example:
    $ uv run pytest tests/unit/query/test_interface_drops.py
"""

import csv
import io
from typing import Any

import pytest

from tests.unit.query.history_testkit import history, minutes, physical_fleet, rankings
from tests.unit.query.query_testkit import Fleet
from vakr.api.export_rankings import export_ranking
from vakr.cli.status_render import render_detail
from vakr.domain.enums import BaselineState
from vakr.domain.errors import StorageError
from vakr.domain.quality import Quality
from vakr.query import ExportFormat, InterfaceRow
from vakr.query.export import export_view
from vakr.query.history_markers import DROP_GAP_TEXT, NO_DROP_COUNTER_TEXT
from vakr.query.history_requests import GraphKind
from vakr.query.history_views import GraphView
from vakr.query.ranking_views import RankingRequest

COUNTED = {"in_error_delta": 1, "out_error_delta": 0, "in_error_rate": 0.02,
           "out_error_rate": 0.0, "in_discards": 5, "out_discards": 900, "in_discard_delta": 0,
           "out_discard_delta": 12, "in_discard_rate": 0.0, "out_discard_rate": 0.2}  # fmt: skip

NEITHER = Quality.IN_DISCARDS_UNSUPPORTED | Quality.OUT_DISCARDS_UNSUPPORTED


def _row(fleet: Fleet) -> InterfaceRow:
    """Return the one interface row of ``core1``.

    Args:
        fleet: The fleet.

    Returns:
        InterfaceRow: The row.

    Raises:
        LookupError: If the device does not exist.
    """
    view = fleet.queries().device_detail("core1")
    if view is None:
        raise LookupError("core1")
    assert "DROP I/O" in render_detail(view)
    return view.interfaces[0]


@pytest.mark.parametrize(
    ("fields", "text", "value", "reason"),
    [
        pytest.param(COUNTED, "0/12", 12, None, id="counted"),
        pytest.param({"in_discard_delta": 0, "out_discard_delta": 0}, "0/0", 0, None, id="zero"),
        pytest.param({}, "—", None, "not measured", id="a sample of the release before"),
        pytest.param({"quality": NEITHER}, "—", None, "not supported", id="no counter"),
        pytest.param({"in_discards": 3, "in_discard_delta": 3,
                      "quality": Quality.OUT_DISCARDS_UNSUPPORTED}, "3/—", None, "not supported",
                     id="one counter of the two"),
        pytest.param({"in_discards": 3, "in_discard_delta": 3, "out_discards": 1,
                      "quality": Quality.DISCARDS_DECREASE}, "3/—", None,
                     "counter went backwards", id="one counter went back"),
        pytest.param({"in_discards": 1, "out_discards": 1}, "—", None, "no previous sample",
                     id="the first count"),
        pytest.param({"quality": Quality.MISSING_FIELDS}, "—", None, "counter not reported",
                     id="lost on the way"),
        pytest.param({"baseline_state": BaselineState.INVALIDATED, "in_bps": None, "out_bps": None,
                      "quality": Quality.BASELINE_UPTIME_RESET}, "—", None,
                     "agent restarted; counters reset", id="a restart"),
    ],
)  # fmt: skip
def test_e57_a_row_says_why_it_has_no_count(
    fields: dict[str, Any], text: str, value: int | None, reason: str | None
) -> None:
    """E.57 #3, #6, RATE-004: three absences keep their own words, and none reads as 0.

    Args:
        fields: The sample's fields.
        text: The text shown.
        value: The sum of both directions.
        reason: Why there is none.

    Returns:
        None

    Raises:
        None
    """
    fleet, _device, iface = physical_fleet()
    minutes(fleet, iface, range(1, 0, -1), **fields)
    row = _row(fleet)
    assert (row.discards.text, row.discards.value, row.discards.reason) == (text, value, reason)
    if fields is COUNTED:
        assert (row.errors.text, row.errors.value) == ("1/0", 1)  # E.57 #13: never added


def _errors_graph(**fields: Any) -> GraphView:
    """Return the errors graph of a port with 20 samples.

    Args:
        **fields: The samples' fields.

    Returns:
        GraphView: The graph.

    Raises:
        LookupError: If the interface does not exist.
    """
    fleet, _device, iface = physical_fleet()
    minutes(fleet, iface, range(20, 0, -1), **fields)
    view = history(fleet).interface_graph(iface.id, GraphKind.ERRORS)
    if view is None:
        raise LookupError("Gi0/0/1")
    return view


def test_e57_the_errors_graph_has_drops_as_series_of_their_own() -> None:
    """E.57 #13, #14, API-012: four series in order, a unit of their own, in the export too.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    view = _errors_graph(**COUNTED)
    assert [(x.metric, x.label, x.unit) for x in view.series] == [
        ("in_errors", "Input errors (east)", None),
        ("out_errors", "Output errors (east)", None),
        ("in_discards", "Input drops (east)", "drop/s"),
        ("out_discards", "Output drops (east)", "drop/s"),
    ]
    assert view.unit.base == "err/s"
    peaks = [max(p.value or 0.0 for p in x.points) for x in view.series]
    assert peaks == [0.02, 0.0, 0.0, 0.2]
    rows = list(csv.DictReader(io.StringIO(export_view(view, ExportFormat.CSV).body.decode())))
    assert {(r["metric"], r["unit"]) for r in rows} == {
        ("in_errors", "err/s"), ("out_errors", "err/s"),
        ("in_discards", "drop/s"), ("out_discards", "drop/s"),
    }  # fmt: skip


@pytest.mark.parametrize(
    ("quality", "words"),
    [(Quality.NONE, DROP_GAP_TEXT), (NEITHER, NO_DROP_COUNTER_TEXT)],
    ids=["before the update", "no counter"],
)
def test_e57_a_stretch_without_drops_says_so_and_the_errors_beside_it_are_whole(
    quality: Quality, words: str
) -> None:
    """E.57 #4, #14: the drops have a gap in words of their own; no other series has a mark.

    Args:
        quality: The samples' flags.
        words: What the gap says.

    Returns:
        None

    Raises:
        None
    """
    view = _errors_graph(in_error_rate=0.0, out_error_rate=0.0, quality=quality)
    errors, drops = view.series[0], view.series[3]
    assert {p.value for p in drops.points} == {None}
    assert words in [m.text for m in drops.markers]
    measured = [p for p in errors.points if p.value is not None]
    assert len(measured) >= 10
    assert {f for p in errors.points for f in p.flags} == set()


def test_e57_many_drops_never_make_a_small_error_rate_read_as_0() -> None:
    """E.57 #14, E.54 #5: the graph's unit is the errors' own, whatever the port drops.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    view = _errors_graph(**COUNTED | {"out_discard_delta": 120_000, "out_discard_rate": 2_000.0})
    assert (view.unit.display, view.unit.divisor) == ("err/s", 1.0)  # not kerr/s
    assert {p.value for p in view.series[3].points if p.value is not None} == {2_000.0}


def test_e57_one_missing_counter_leaves_the_other_direction_and_the_traffic_clean() -> None:
    """E.57 #3, #4: only the outbound drops say that the device has no counter.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    lacks = Quality.OUT_DISCARDS_UNSUPPORTED
    view = _errors_graph(**COUNTED | {"out_discards": None, "out_discard_delta": None,
                                      "out_discard_rate": None, "quality": lacks})  # fmt: skip
    *others, outbound = view.series
    assert {f for x in others for p in x.points for f in p.flags} == set()
    assert NO_DROP_COUNTER_TEXT in [m.text for m in outbound.markers]
    assert NO_DROP_COUNTER_TEXT not in [m.text for x in others for m in x.markers]


def test_e57_drops_stand_beside_the_ranking_of_errors_and_do_not_change_it() -> None:
    """E.57 #15, DASH-004: the port with most drops ranks by its errors; unmeasured is null.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, device, few = physical_fleet()
    many = fleet.interface(device, "Gi0/0/2", if_type=6, if_high_speed=1000)
    old = fleet.interface(device, "Gi0/0/3", if_type=6, if_high_speed=1000)
    minutes(fleet, few, range(5, 0, -1), in_error_delta=1, out_error_delta=0,
            in_discard_delta=1000, out_discard_delta=2000)  # fmt: skip
    minutes(fleet, many, range(5, 0, -1), in_error_delta=9, out_error_delta=0,
            in_discard_delta=0, out_discard_delta=0)  # fmt: skip
    minutes(fleet, old, range(5, 0, -1), in_error_delta=0, out_error_delta=0)
    none, half = (fleet.interface(device, f"Gi0/0/{n}", if_type=6, if_high_speed=1000)
                  for n in (4, 5))  # fmt: skip
    minutes(fleet, none, range(5, 0, -1), in_error_delta=0, out_error_delta=0, quality=NEITHER)
    minutes(fleet, half, range(5, 0, -1), in_error_delta=0, out_error_delta=0, in_discard_delta=2,
            quality=Quality.OUT_DISCARDS_UNSUPPORTED)  # fmt: skip
    view = rankings(fleet).top_errors(RankingRequest())
    shown = [(r.interface.name, r.errors, r.in_discards, r.out_discards, r.discards_reason)
             for r in view.rows]  # fmt: skip
    assert shown == [
        ("Gi0/0/2", 45, 0, 0, None), ("Gi0/0/1", 5, 5000, 10000, None),
        ("Gi0/0/3", 0, None, None, "not measured"), ("Gi0/0/4", 0, None, None, "not supported"),
        ("Gi0/0/5", 0, 10, None, "not supported"),
    ]  # fmt: skip
    text = export_ranking(view, ExportFormat.CSV).body.decode()
    table = list(csv.reader(io.StringIO(text)))
    # Last, so no column moved.
    assert table[0][-4:] == ["timezone", "in_discards", "out_discards", "discards_reason"]
    assert [r[-3:] for r in table[1:]] == [
        ["0", "0", ""], ["5000", "10000", ""], ["", "", "not measured"], ["", "", "not supported"],
        ["10", "", "not supported"],
    ]  # fmt: skip


def test_e57_a_ranking_without_its_drops_keeps_its_rows_and_says_why(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """E.57 #15, invariant 2: trouble with the second read never empties the ranking.

    Args:
        monkeypatch: Breaks the read of drops.

    Returns:
        None

    Raises:
        None
    """

    def broken(*_: object) -> None:
        """Fail as a store in trouble does.

        Args:
            *_: Ignored.

        Returns:
            None

        Raises:
            StorageError: Always.
        """
        raise StorageError("the database is locked", retryable=True)

    fleet, _device, iface = physical_fleet()
    minutes(fleet, iface, range(5, 0, -1), in_error_delta=1, out_error_delta=0)
    monkeypatch.setattr(
        "vakr.adapters.memory.telemetry_history.MemoryHistoryQuery.discard_totals", broken
    )
    view = rankings(fleet).top_errors(RankingRequest())
    assert [(r.errors, r.in_discards) for r in view.rows] == [(5, None)]
    assert view.notes == ("Dropped packets are unavailable: the database is locked",)
