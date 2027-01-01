"""A ranking that compares names only for equal scores ranks as one that compares all (E.61 #24).

``as_before`` builds the key of every interface and sorts them all, as the rankings did until
a large network made that slow. It stays here as the reference.

Dependencies:
    pytest; tests.contract.contract_samples; vakr.query.ranking_rows, catalog_scope.

Example:
    $ uv run pytest tests/unit/query/test_ranking_order.py
"""

import random
from collections.abc import Callable, Sequence
from datetime import timedelta

import pytest

from tests.contract import contract_samples as samples
from tests.unit.query.query_testkit import NOW
from vakr.adapters.memory import memory_uow_factory
from vakr.domain.interfaces import Interface
from vakr.domain.series import TimeWindow
from vakr.ports.telemetry.rankings import RankingScan, WindowSummary
from vakr.query import IndexCache, QuerySettings, RankingRequest
from vakr.query.catalog_index import CatalogIndex
from vakr.query.catalog_scope import InterfaceScope, interface_ref, place_key, ref_key
from vakr.query.history_limits import EXCLUDED_SHOWN
from vakr.query.ranking_rows import error_rows, per_million, utilization_rows
from vakr.query.read_by import ReadBy

type Key = tuple[float, ...]
WINDOW = TimeWindow(NOW - timedelta(minutes=15), NOW)
EAST = samples.collector("east")


def _index() -> CatalogIndex:
    """Return an inventory whose names tie, differ in case, or are missing.

    Args:
        None

    Returns:
        CatalogIndex: 12 devices with 25 ports each.

    Raises:
        None
    """
    factory = memory_uow_factory()
    with factory() as uow:
        for d in range(12):
            device = uow.devices.add(samples.device(("sw", "SW", "sw-0")[d % 3] + str(d)))
            for p in range(25):
                name = "" if p == 0 else f"Gi1/0/{p}" if p % 2 else f"gi1/0/0{p}"
                uow.interfaces.add(samples.interface(
                    device.id, name, if_descr="" if p == 0 else name, if_index=p + 1,
                    if_type=6 if p % 7 else 131, if_high_speed=1000,
                ))  # fmt: skip
        uow.commit()
    return IndexCache(factory).get()


def _scan(index: CatalogIndex, seed: int) -> RankingScan:
    """Return summaries with many equal figures, zeros, and figures that are missing.

    Args:
        index: The inventory.
        seed: The source of the figures.

    Returns:
        RankingScan: A summary of most interfaces.

    Raises:
        None
    """
    chance = random.Random(seed)  # noqa: S311 - the same figures in every run
    rates = (None, 0.0, 1e6, 1e6, 5e8, chance.random() * 1e9)
    found = tuple(
        WindowSummary(i.id, 15, 14, 13, chance.choice(rates), chance.choice(rates),
                      chance.choice((0, 15, 15)), chance.choice((0, 0, 0, 3)),
                      chance.choice((0, 0, 0, 3)), chance.choice((None, 0, 1000, 10**6)))
        for i in index.interfaces if chance.random() < 0.8
    )  # fmt: skip
    return RankingScan(found, truncated=False)


def as_before(index: CatalogIndex, scores: Sequence[tuple[Key, Interface]]) -> list[Interface]:
    """Sort every interface by its score and its whole reference.

    Args:
        index: The inventory.
        scores: Each interface with its score, the smallest first.

    Returns:
        list[Interface]: All of them, in order.

    Raises:
        None
    """
    return [i for _, i in sorted(
        scores, key=lambda x: (x[0], ref_key(interface_ref(index, x[1]))))]  # fmt: skip


def _errors(s: WindowSummary) -> Key | None:
    """Return the score of the ranking by errors.

    Args:
        s: The summary.

    Returns:
        Key | None: The score; ``None`` for an interface that is left out.

    Raises:
        None
    """
    if s.error_samples == 0:
        return None
    share = per_million(s.in_errors + s.out_errors, s.packets)
    return -(s.in_errors + s.out_errors), share is None, -(share or 0.0)


def _use(s: WindowSummary) -> Key | None:
    """Return the score of the ranking by utilization of ports of one speed.

    Args:
        s: The summary.

    Returns:
        Key | None: The score; ``None`` for an interface that is left out.

    Raises:
        None
    """
    rates = [r for r in (s.in_p95_bps, s.out_p95_bps) if r is not None]
    return (-max(rates),) if rates else None


@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize("limit", [1, 10, 100])
@pytest.mark.parametrize(("rank", "score"), [(error_rows, _errors), (utilization_rows, _use)])
def test_e61_24_names_decide_only_between_equal_scores(
    seed: int, limit: int, rank: Callable, score: Callable[[WindowSummary], Key | None]
) -> None:
    """E.61 #24, E.17 #13: the same rows in the same order, and the same ones left out.

    Args:
        seed: The source of the figures.
        limit: How many rows.
        rank: The ranking.
        score: Its score, worked out here.

    Returns:
        None

    Raises:
        None
    """
    index = _index()
    scan = _scan(index, seed)
    rows, (excluded, left_out), candidates = rank(
        index, scan, RankingRequest(limit=limit), WINDOW, QuerySettings(), ReadBy(EAST),
        InterfaceScope().select(index),
    )  # fmt: skip
    by_id = {s.interface_id: s for s in scan.items}
    scores, without = [], []
    for i in index.interfaces:
        found = score(by_id[i.id]) if i.id in by_id else None
        if found is None or (rank is utilization_rows and i.if_type == 131):
            without.append(((0.0,), i))
        else:
            scores.append((found, i))
    ranked = as_before(index, scores)[:limit]
    assert [r.interface for r in rows] == [interface_ref(index, i) for i in ranked]
    assert [r.rank for r in rows] == list(range(1, len(ranked) + 1))
    expected = [interface_ref(index, i) for i in as_before(index, without)[:EXCLUDED_SHOWN]]
    assert [x.interface for x in excluded] == expected
    assert (left_out, candidates) == (len(without), len(index.interfaces))


def test_e61_24_a_place_is_the_key_of_the_whole_reference() -> None:
    """E.61 #24: one order, with a name, without one, and with a device that is not known.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    index = _index()
    for i in index.interfaces:
        assert place_key(index, i) == ref_key(interface_ref(index, i))
    index.devices.clear()
    for i in index.interfaces:
        assert place_key(index, i) == ref_key(interface_ref(index, i))


def test_e61_24_a_ranking_of_nothing_is_empty() -> None:
    """E.61 #24, invariant 2: without one summary, every interface is left out with its reason.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    index = _index()
    for rank in (error_rows, utilization_rows):
        nothing = RankingScan((), truncated=False)
        rows, (excluded, left_out), _ = rank(
            index, nothing, RankingRequest(), WINDOW, QuerySettings(), ReadBy(EAST),
            index.interfaces,
        )  # fmt: skip
        assert (rows, len(excluded), left_out) == ((), EXCLUDED_SHOWN, len(index.interfaces))
        assert "no samples from east in the window" in {x.reason for x in excluded}
