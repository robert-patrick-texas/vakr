"""Utilization against a circuit's rate, in every view (RATE-008, RATE-T10, E.41 #13, #14, #16).

A 1 Gb/s port carries a circuit of 100 Mb/s down and 20 Mb/s up. Each view
measures inbound against 100 Mb/s and outbound against 20 Mb/s, and names
the source. The collector's flag and its counter-wrap check never see the
circuit.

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
from vakr.domain.enums import CounterFamily, UptimeContinuity
from vakr.domain.interfaces import Interface, InterfaceAnnotation
from vakr.domain.quality import Quality
from vakr.logic.baseline import RateContext
from vakr.logic.capacity import CapacityInputs
from vakr.logic.circuit_capacity import CircuitRates
from vakr.logic.counters import CounterSample
from vakr.logic.rates import compute_rates
from vakr.query import DeviceDetailView, ExportFormat, GraphKind, from_jsonable, to_jsonable
from vakr.query import interface_capacity as module
from vakr.query.catalog_order import InterfaceListRequest, InterfaceSort
from vakr.query.graph_build import CAPACITY_NOTE
from vakr.query.interface_capacity import capacity_of

DOWN, UP = 100_000_000, 20_000_000
WAN = InterfaceAnnotation(is_wan_circuit=True, contracted_bps=DOWN)


@pytest.fixture
def fleet(monkeypatch: pytest.MonkeyPatch) -> tuple[Fleet, Interface]:
    """Build one circuit whose rates differ: 50 Mb/s in, 15 Mb/s out, on a 1 Gb/s port.

    Args:
        monkeypatch: Gives the marked circuit two rates, which storage cannot hold yet.

    Returns:
        tuple: The fleet and the circuit's interface.

    Raises:
        None
    """
    monkeypatch.setattr(
        module, "circuit_rates", lambda a: CircuitRates(DOWN, UP) if a == WAN else CircuitRates()
    )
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
    assert current.capacity.text == "in 100 Mb/s (circuit rate), out 20.0 Mb/s (circuit rate)"
    detail = built.queries().device_detail("core1")
    assert detail is not None
    assert from_jsonable(DeviceDetailView, json.loads(json.dumps(to_jsonable(detail)))) == detail
    text = render_detail(detail)
    assert current.capacity.text in text
    busiest = catalog(built).interface_list(InterfaceListRequest(sort=InterfaceSort.UTILIZATION))
    assert busiest.rows[0].ref.name == "Gi0/0/2"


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


def test_e41_a_contracted_rate_is_the_capacity_both_ways() -> None:
    """E.41 #13, #17: a full 100 Mb/s circuit on a 1 Gb/s port reads 100%; so does a tunnel's.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    built, device, _ = physical_fleet()
    note = InterfaceAnnotation(contracted_bps=DOWN)
    port = built.interface(device, "Gi0/0/2", if_type=ETHERNET, if_high_speed=1000, annotation=note)
    tunnel = built.interface(device, "Tu1", if_type=TUNNEL, if_speed=100_000, annotation=note)
    for iface in (port, tunnel):
        minutes(built, iface, range(15, 0, -1), in_bps=1e8, out_bps=1e7)
        cap = capacity_of(iface)
        assert cap is not None
        assert (cap.inbound, cap.inbound.label) == (cap.outbound, "circuit rate")
    rows = rankings(built).top_utilization().rows
    assert [(r.interface.name, r.in_p95_pct, r.out_p95_pct) for r in rows] == [
        ("Gi0/0/2", 100.0, 10.0),
        ("Tu1", 100.0, 10.0),
    ]


def test_rate_t10_a_burst_above_the_circuit_rate_sets_no_flag() -> None:
    """RATE-T10: 200 Mb/s on a 100 Mb/s circuit reads 200%, unflagged; the port could carry it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    built, device, _ = physical_fleet()
    note = InterfaceAnnotation(contracted_bps=DOWN)
    wan = built.interface(device, "Gi0/0/2", if_type=ETHERNET, if_high_speed=1000, annotation=note)
    samples = [CounterSample(CounterFamily.HC64, in_octets=n) for n in (0, 200_000_000 * 60 // 8)]
    port = CapacityInputs(if_high_speed_mbps=wan.if_high_speed)
    result = compute_rates(*samples, RateContext(60.0, 60.0, UptimeContinuity.CONTINUOUS, port))
    assert Quality.RATE_EXCEEDS_CAPACITY not in result.quality
    built.poll(device)
    built.sample(wan, in_bps=result.in_octets.rate, quality=result.quality)
    detail = built.queries().device_detail("core1")
    assert detail is not None
    row = next(r for r in detail.interfaces if r.name == "Gi0/0/2")
    assert row.in_util.text == "200.0%"
