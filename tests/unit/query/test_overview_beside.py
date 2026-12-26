"""E.68: an overview ranks in threads of its own, and says and raises what it did before.

Dependencies:
    pytest, threading; tests.unit.query.history_testkit; vakr.query.overview.

Example:
    $ uv run pytest tests/unit/query/test_overview_beside.py
"""

import threading
from dataclasses import replace
from datetime import timedelta
from unittest.mock import patch

import pytest

from tests.contract.contract_samples import API_MANAGED
from tests.unit.query.history_testkit import minutes, overview, physical_fleet, rankings
from vakr.domain.errors import StorageError
from vakr.domain.interfaces import Interface, InterfaceAnnotation
from vakr.query import RankingRequest
from vakr.query.catalog_scope import InterfaceScope
from vakr.query.history_fetch import history_of
from vakr.query.overview import OverviewQueries
from vakr.query.overview_views import OverviewView


def _service() -> tuple[OverviewQueries, Interface]:
    """Return the overview of one port with 15 samples, one each minute.

    Args:
        None

    Returns:
        tuple: The service, and the port.

    Raises:
        None
    """
    fleet, _, port = physical_fleet()
    minutes(fleet, port, range(15, 0, -1), in_bps=lambda m: m * 1e7, out_bps=1e6,
            in_error_delta=2, out_error_delta=0)  # fmt: skip
    return overview(fleet), port


def test_e68_1_the_rankings_run_beside_and_no_thread_is_left() -> None:
    """E.68 #1, 12.2: both rank in a thread that ends with the request, as they do alone.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    service, _ = _service()
    before, ran = set(threading.enumerate()), []
    use, errors = service.rankings.top_utilization, service.rankings.top_errors
    with (
        patch.object(service.rankings, "top_utilization",
                     lambda r: (ran.append(threading.current_thread()), use(r))[1]),
        patch.object(service.rankings, "top_errors",
                     lambda r: (ran.append(threading.current_thread()), errors(r))[1]),
    ):  # fmt: skip
        view = service.overview()
    assert len(ran) == 2
    assert not before & set(ran)
    assert set(threading.enumerate()) == before
    assert (view.top_utilization, view.top_errors) == (use(), errors())
    assert view.top_utilization.rows[0].score_pct == 15.0
    assert view.top_errors.rows[0].errors == 30


def test_e68_1_trouble_with_telemetry_is_said_as_before() -> None:
    """E.68 #1, UI-014: a scan that fails makes both rankings unavailable, with the reason.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    service, _ = _service()
    telemetry = service._telemetry
    assert telemetry is not None
    lost = StorageError("disk lost", retryable=True)
    with patch.object(type(history_of(telemetry())), "window_summaries", side_effect=lost):
        view = service.overview()
    for ranking in (view.top_utilization, view.top_errors):
        assert (ranking.available, ranking.rows) == (False, ())
        assert ranking.reason == "telemetry unavailable: disk lost"
    assert view.devices.total == 1
    assert service.overview().top_errors.available  # a failure is not kept


@pytest.mark.parametrize("part", ["top_utilization", "top_errors", "inventory"])
def test_e68_1_an_error_reaches_the_caller_and_no_thread_is_left(part: str) -> None:
    """E.68 #1: what a ranking or the judgement raises, the overview raises.

    Args:
        part: What fails.

    Returns:
        None

    Raises:
        None
    """
    service, _ = _service()
    before = set(threading.enumerate())
    whose = service._index if part == "inventory" else service.rankings
    lost = StorageError("metadata lost", retryable=True)
    with patch.object(whose, part, side_effect=lost), pytest.raises(StorageError, match="lost"):
        service.overview()
    assert set(threading.enumerate()) == before


def test_e68_2_the_next_minute_and_a_changed_inventory_count_at_once() -> None:
    """E.68 #2, invariant 2: what the last minute kept changes no answer of this one.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, _, port = physical_fleet()
    minutes(fleet, port, range(15, 0, -1), in_bps=lambda m: m * 1e7, out_bps=1e6)
    service = overview(fleet)

    def fresh() -> OverviewView:
        """Work the overview out with nothing kept.

        Args:
            None

        Returns:
            OverviewView: The answer.

        Raises:
            None
        """
        return overview(fleet).overview()

    first = service.overview()
    assert first == fresh()
    fleet.clock.advance(timedelta(minutes=1))
    second = service.overview()
    assert second == fresh()
    assert second.top_utilization.rows[0].score_pct < first.top_utilization.rows[0].score_pct
    with fleet.uow() as uow:
        stored = uow.interfaces.get(port.id)
        assert stored is not None
        note = replace(stored.annotation, is_wan_circuit=True, carrier="ACME")
        uow.interfaces.update(replace(stored, annotation=note), writer=API_MANAGED)
        uow.commit()
    third = service.overview()
    assert third == fresh()
    assert len(service.rankings._chosen._found) == 1  # a list of the old inventory is gone
    assert (third.filters.carriers, third.filters.wan_circuits) == (("ACME",), 1)


def test_e68_2_each_scope_has_a_list_of_its_own() -> None:
    """E.68 #2, UI-008: a service that ranked one scope ranks the next one as a fresh one does.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, device, port = physical_fleet()
    note = InterfaceAnnotation(is_wan_circuit=True, carrier="ACME")
    wan = fleet.interface(device, "Gi0/0/2", if_type=6, if_high_speed=1000, annotation=note)
    for each in (port, wan):
        minutes(fleet, each, range(15, 0, -1), in_bps=1e7, out_bps=1e6, in_error_delta=2,
                out_error_delta=0)  # fmt: skip
    service = rankings(fleet)
    for scope, ranked in ((InterfaceScope(), {port.id, wan.id}),
                          (InterfaceScope(wan_only=True), {wan.id}),
                          (InterfaceScope(carrier="none"), set())):  # fmt: skip
        request = RankingRequest(scope=scope)
        for rank in ("top_utilization", "top_errors"):
            view = getattr(service, rank)(request)
            assert view == getattr(rankings(fleet), rank)(request)
            assert view.candidates == len(ranked)
            assert {r.interface.interface_id for r in view.rows} == ranked


def test_e68_2_an_overview_lists_the_interfaces_in_scope_once() -> None:
    """E.68 #2: both rankings and the quick filters share one list of the default scope.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    service, _ = _service()
    select = InterfaceScope.select
    with patch.object(InterfaceScope, "select", autospec=True, side_effect=select) as listed:
        service.overview()
    assert [c.args[0] for c in listed.call_args_list].count(InterfaceScope()) == 1
