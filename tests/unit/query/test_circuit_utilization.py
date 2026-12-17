"""Utilization against a circuit's rate, in every view (RATE-008, E.41 #12, #13, #16).

A 1 Gb/s port carries a circuit of 100 Mb/s down and 20 Mb/s up. Each view
measures inbound against 100 Mb/s and outbound against 20 Mb/s, and names
the source. RATE-T10 is in ``test_col_circuit_burst.py``.

Dependencies:
    pytest; tests.unit.query.history_testkit, query_testkit.

Example:
    $ uv run pytest tests/unit/query/test_circuit_utilization.py
"""

import csv
import io
import json

import pytest

from tests.unit.query.history_testkit import (
    ETHERNET,
    TUNNEL,
    catalog,
    history,
    minutes,
    physical_fleet,
    rankings,
)
from tests.unit.query.query_testkit import Fleet
from vakr.api.export_rankings import export_ranking
from vakr.cli.status_render import render_detail
from vakr.domain.interfaces import Interface, InterfaceAnnotation
from vakr.domain.quality import Quality
from vakr.query import DeviceDetailView, ExportFormat, GraphKind, from_jsonable, to_jsonable
from vakr.query.catalog_order import InterfaceListRequest, InterfaceSort
from vakr.query.graph_build import CAPACITY_NOTE
from vakr.tui.columns import INTERFACE_COLUMNS

DOWN, UP = 100_000_000, 20_000_000
WAN = InterfaceAnnotation(is_wan_circuit=True, down_bps=DOWN, up_bps=UP)


@pytest.fixture
def fleet() -> tuple[Fleet, Interface]:
    """Build one circuit whose rates differ: 50 Mb/s in, 15 Mb/s out, on a 1 Gb/s port.

    Args:
        None

    Returns:
        tuple: The fleet and the circuit's interface.

    Raises:
        None
    """
    found, device, _ = physical_fleet()
    wan = found.interface(device, "Gi0/0/2", if_type=ETHERNET, if_high_speed=1000, annotation=WAN)
    found.poll(device)
    minutes(found, wan, range(15, 0, -1), in_bps=50e6, out_bps=15e6)
    return found, wan


def test_rate_008_rows_measure_each_direction_against_its_rate(
    fleet: tuple[Fleet, Interface],
) -> None:
    """RATE-008, E.41 #16: the interface row, the WAN row, and the socket's answer agree.

    Args:
        fleet: The circuit.

    Returns:
        None

    Raises:
        None
    """
    built, _ = fleet
    (row,) = catalog(built).wan_circuits().rows
    current = row.current
    assert (current.in_util.value, current.out_util.value) == (50.0, 75.0)
    assert (current.in_capacity.value, current.out_capacity.value) == (DOWN, UP)
    assert current.capacity.text == "in 100 Mb/s, out 20.0 Mb/s (circuit rate)"
    capacity = next(c for c in INTERFACE_COLUMNS if c.key == "capacity")
    assert len(current.capacity.text) <= capacity.max_width  # the TUI shows all of it
    detail = built.queries().device_detail("core1")
    assert detail is not None
    assert from_jsonable(DeviceDetailView, json.loads(json.dumps(to_jsonable(detail)))) == detail
    text = render_detail(detail)
    assert current.capacity.text in text
    busiest = catalog(built).interface_list(InterfaceListRequest(sort=InterfaceSort.UTILIZATION))
    assert busiest.rows[0].ref.name == "Gi0/0/2"


def test_rate_009_the_flag_is_worded_as_the_ports_limit(fleet: tuple[Fleet, Interface]) -> None:
    """RATE-009, E.41 #14: beside a percentage of the circuit's rate, the flag names the port.

    Args:
        fleet: The circuit.

    Returns:
        None

    Raises:
        None
    """
    built, wan = fleet
    built.sample(wan, ago=5, in_bps=1.2e9, out_bps=1e6, quality=Quality.RATE_EXCEEDS_CAPACITY)
    (row,) = catalog(built).wan_circuits().rows
    assert row.current.in_util.text == "1200.0% (over port speed)"
    column = next(c for c in INTERFACE_COLUMNS if c.key == "in_util")
    assert len(row.current.in_util.text) <= column.max_width


def test_dash_t01_ranking_and_export_give_both_capacities(fleet: tuple[Fleet, Interface]) -> None:
    """DASH-T01, API-012, E.41 #16: the higher percentage ranks, not the higher rate.

    Args:
        fleet: The circuit.

    Returns:
        None

    Raises:
        None
    """
    view = rankings(fleet[0]).top_utilization()
    (row,) = view.rows
    assert (row.in_p95_pct, row.out_p95_pct) == (50.0, 75.0)
    assert (row.score_pct, row.direction) == (75.0, "out")
    (line,) = csv.DictReader(io.StringIO(export_ranking(view, ExportFormat.CSV).body.decode()))
    columns = ("in_capacity_bps", "in_capacity_source", "out_capacity_bps", "out_capacity_source")
    assert [line[c] for c in columns] == ["100000000", "circuit rate", "20000000", "circuit rate"]


def test_12_6_graphs_draw_two_lines_and_scale_each_direction(
    fleet: tuple[Fleet, Interface],
) -> None:
    """12.6, E.41 #16: two capacity lines named by direction, and a percentage of each.

    Args:
        fleet: The circuit.

    Returns:
        None

    Raises:
        None
    """
    built, wan = fleet
    traffic = history(built).interface_graph(wan.id, GraphKind.TRAFFIC)
    assert traffic is not None
    assert [(r.kind, r.value, r.label) for r in traffic.references] == [
        ("capacity_in", 1e8, "Inbound capacity 100 Mbit/s (circuit rate)"),
        ("capacity_out", 2e7, "Outbound capacity 20 Mbit/s (circuit rate)"),
    ]
    percent = history(built).interface_graph(wan.id, GraphKind.UTILIZATION)
    assert percent is not None
    assert [s.points[-1].value for s in percent.series] == pytest.approx([50.0, 75.0])
    assert percent.notes == (
        "Inbound capacity 100 Mbit/s (circuit rate).",
        "Outbound capacity 20 Mbit/s (circuit rate).",
        CAPACITY_NOTE,
    )


@pytest.mark.parametrize(
    ("note", "source"),
    [
        (InterfaceAnnotation(down_bps=DOWN, up_bps=DOWN), ("circuit rate", "circuit rate")),
        (InterfaceAnnotation(port_bps=DOWN), ("circuit port speed", "circuit port speed")),
        (InterfaceAnnotation(port_bps=DOWN, up_bps=DOWN), ("circuit port speed", "circuit rate")),
    ],
)
def test_e41_a_blank_rate_takes_the_port_speed(
    note: InterfaceAnnotation, source: tuple[str, str]
) -> None:
    """E.41 #12, #13: a full 100 Mb/s circuit on a 1 Gb/s port reads 100%; so does a tunnel's.

    Args:
        note: A circuit whose rates are 100 Mb/s each way, stated or from the port speed.
        source: The labels the views show, in and out.

    Returns:
        None

    Raises:
        None
    """
    built, device, _ = physical_fleet()
    port = built.interface(device, "Gi0/0/2", if_type=ETHERNET, if_high_speed=1000, annotation=note)
    tunnel = built.interface(device, "Tu1", if_type=TUNNEL, if_speed=100_000, annotation=note)
    for iface in (port, tunnel):
        minutes(built, iface, range(15, 0, -1), in_bps=1e8, out_bps=1e7)
    rows = rankings(built).top_utilization().rows
    assert [(r.interface.name, r.in_p95_pct, r.out_p95_pct) for r in rows] == [
        ("Gi0/0/2", 100.0, 10.0),
        ("Tu1", 100.0, 10.0),
    ]
    assert {(r.in_capacity_source, r.out_capacity_source) for r in rows} == {source}
