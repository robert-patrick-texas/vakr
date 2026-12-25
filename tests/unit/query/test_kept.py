"""E.28, E.65 #2 and #3: one scan for all who ask at once, and a ranking kept while it is true.

Dependencies:
    pytest, threading; tests.unit.query.history_testkit, query_testkit; vakr.query.kept.

Example:
    $ uv run pytest tests/unit/query/test_kept.py
"""

import threading
import time
from dataclasses import replace
from unittest.mock import patch

import pytest

from tests.contract.contract_samples import API_MANAGED
from tests.unit.query.history_testkit import minutes, physical_fleet
from tests.unit.query.history_testkit import rankings as service_of
from vakr.domain.errors import StorageError
from vakr.query import rankings
from vakr.query.history_fetch import history_of
from vakr.query.kept import Kept
from vakr.query.ranking_rows import utilization_rows
from vakr.query.ranking_views import RankingRequest


def test_e65_3_who_asks_at_one_time_shares_one_answer() -> None:
    """E.65 #3: eight threads, one piece of work; another key does not wait for it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kept, made, found = Kept[str, int](2), [], []
    working, go_on = threading.Event(), threading.Event()

    def make() -> int:
        """Work until the test says so.

        Args:
            None

        Returns:
            int: The answer.

        Raises:
            None
        """
        made.append(1)
        working.set()
        assert go_on.wait(10)
        return 7

    threads = [threading.Thread(target=lambda: found.append(kept.get("a", make))) for _ in range(8)]
    for t in threads:
        t.start()
    assert working.wait(10)
    assert kept.get("b", lambda: 1) == 1
    time.sleep(0.05)
    go_on.set()
    for t in threads:
        t.join(10)
    assert (made, found) == ([1], [7] * 8)


def test_e65_3_a_failure_is_not_kept_and_the_oldest_goes_first() -> None:
    """E.65 #3: an error reaches the caller, the next one tries again, and the size is bounded.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kept = Kept[str, int](2)
    with pytest.raises(ZeroDivisionError):
        kept.get("a", lambda: 1 // 0)
    assert [kept.get(k, lambda: 1) for k in "ab"] == [1, 1]
    assert kept.get("a", lambda: 2) == 1  # used now, so "b" is the oldest
    kept.get("c", lambda: 1)
    assert (kept.get("a", lambda: 3), kept.get("b", lambda: 3)) == (1, 3)
    kept.clear()
    assert kept.get("a", lambda: 4) == 4


def test_e65_2_a_ranking_is_kept_until_the_inventory_changes() -> None:
    """E.65 #2, invariant 2: the same rows without ranking again; a new capacity counts at once.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, _, port = physical_fleet()
    minutes(fleet, port, range(15, 0, -1), in_bps=5e8, out_bps=1e8)
    service, ranked = service_of(fleet), []

    def counted(*args: object) -> tuple:
        """Note one ranking, then rank.

        Args:
            *args: What ``utilization_rows`` takes.

        Returns:
            tuple: What it returns.

        Raises:
            None
        """
        ranked.append(1)
        return utilization_rows(*args)  # ty: ignore[invalid-argument-type]

    with patch.object(rankings, "utilization_rows", counted):
        first = service.top_utilization()
        assert service.top_utilization() == first
        assert len(ranked) == 1
        service.top_utilization(RankingRequest(limit=3))
        assert len(ranked) == 2
        with fleet.uow() as uow:
            stored = uow.interfaces.get(port.id)
            assert stored is not None
            note = replace(stored.annotation, capacity_override_bps=500_000_000)
            uow.interfaces.update(replace(stored, annotation=note), writer=API_MANAGED)
            uow.commit()
        assert service.top_utilization().rows[0].score_pct == 100.0
        assert len(ranked) == 3


def test_e65_2_drops_are_read_once_for_a_window_and_a_failure_is_tried_again() -> None:
    """E.65 #2, E.57 #15: the note of a failed read goes away with the next answer.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet, _, port = physical_fleet()
    minutes(fleet, port, range(15, 0, -1), in_error_delta=2, out_error_delta=0)
    service = service_of(fleet)
    history = type(history_of(fleet.telemetry()))
    with patch.object(history, "discard_totals", side_effect=StorageError("lost", retryable=True)):
        assert "unavailable" in service.top_errors().notes[0]
    with patch.object(history, "discard_totals", autospec=True,
                      side_effect=history.discard_totals) as read:  # fmt: skip
        assert service.top_errors().notes == ()
        assert service.top_errors().rows == service.top_errors().rows
        assert read.call_count == 1
