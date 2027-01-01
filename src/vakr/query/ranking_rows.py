"""Ranking rows from one window scan: the E.17 #13 and #15 rules (DASH-003..005).

Each function takes the interfaces in scope and the scan's per-interface
summaries and returns ranked rows, the excluded interfaces (capped, with
the full count), and how many interfaces were candidates. Ties in score
break in natural device-then-interface name order, then UUID, so rankings
are stable.

Dependencies:
    vakr.logic.ranking: Expected samples and exclusion words.
    vakr.ports.telemetry.rankings: Scan results.
    vakr.query.*: Index, scope, capacity, and views.

Safety:
    Pure; unavailable samples reduce coverage and never lower a score.

Example:
    >>> per_million(4, 2_000_000), per_million(4, 0), per_million(4, None)
    (2.0, None, None)
"""

import heapq
from collections.abc import Sequence
from dataclasses import replace

from vakr.domain.interfaces import Interface
from vakr.domain.series import TimeWindow
from vakr.logic.circuit_capacity import DirectionalCapacity
from vakr.logic.ranking import NO_BASELINE, expected_samples
from vakr.ports.telemetry.rankings import DropTotals, RankingScan, WindowSummary
from vakr.query.catalog_index import CatalogIndex
from vakr.query.catalog_scope import interface_ref, place_key
from vakr.query.history_limits import EXCLUDED_SHOWN
from vakr.query.interface_capacity import capacity_of, no_capacity_reason
from vakr.query.interface_drops import NOT_MEASURED, NOT_SUPPORTED
from vakr.query.ranking_views import (
    CoverageView,
    ErrorRow,
    ExcludedRow,
    RankingRequest,
    UtilizationRow,
)
from vakr.query.read_by import ReadBy
from vakr.query.settings import QuerySettings

type Excluded = tuple[tuple[ExcludedRow, ...], int]
type Percents = tuple[float | None, float | None]
type Score = tuple[float, ...]
"""The numbers that an interface ranks by, the smallest first."""


def per_million(errors: int, packets: int | None) -> float | None:
    """Return errors per million packets, when packets are known and moved (E.17 #13).

    Args:
        errors: Error count.
        packets: Packet count over the same samples, if known.

    Returns:
        float | None: The ratio, or ``None``.

    Raises:
        None
    """
    return errors * 1_000_000 / packets if packets else None


def _expected(index: CatalogIndex, iface: Interface, window_s: float, s: QuerySettings) -> int:
    """Return how many samples the window should hold for an interface's device.

    Args:
        index: The inventory.
        iface: The interface.
        window_s: Window length in seconds.
        s: Settings, for the default interval.

    Returns:
        int: Whole intervals in the window, at least 1.

    Raises:
        None
    """
    device = index.devices.get(iface.device_id)
    interval = (device.poll_interval_s if device else None) or s.default_interval_s
    return expected_samples(window_s, interval)


def _top(
    index: CatalogIndex, scores: Sequence[Score], ranked: Sequence[Interface], limit: int
) -> list[int]:
    """Return the places of the first interfaces of a ranking.

    Scores and interfaces are lists beside each other. A tuple for each interface that holds
    both is one more object for Python's garbage collector, which then runs in full while a
    large network is ranked (E.68 #3).

    The names decide only between equal scores, so they are compared only for interfaces
    that can be among the first: a large network has some thousands that can not.

    Args:
        index: The inventory.
        scores: What each interface ranks by.
        ranked: The interfaces, beside their scores.
        limit: How many to return.

    Returns:
        list[int]: Places in both lists, the smallest scores first, then by name.

    Raises:
        None
    """
    if not scores:
        return []
    last = heapq.nsmallest(limit, scores)[-1]
    near = [n for n, score in enumerate(scores) if score <= last]
    return sorted(near, key=lambda n: (scores[n], place_key(index, ranked[n])))[:limit]


def _left_out(index: CatalogIndex, excluded: Sequence[tuple[Interface, str]]) -> Excluded:
    """Name the first of the interfaces that a ranking leaves out, and count them.

    Args:
        index: The inventory.
        excluded: Each one with the reason, in any order.

    Returns:
        Excluded: The first by name, and the total.

    Raises:
        None
    """
    first = heapq.nsmallest(EXCLUDED_SHOWN, excluded, key=lambda x: place_key(index, x[0]))
    return tuple(ExcludedRow(interface_ref(index, i), why) for i, why in first), len(excluded)


def utilization_rows(
    index: CatalogIndex,
    scan: RankingScan,
    request: RankingRequest,
    window: TimeWindow,
    settings: QuerySettings,
    by: ReadBy,
    candidates: Sequence[Interface],
) -> tuple[tuple[UtilizationRow, ...], Excluded, int]:
    """Rank by the higher directional p95 utilization; ties report inbound.

    Args:
        index: The inventory.
        scan: Per-interface summaries, each from one collector.
        request: The ``RankingRequest``, for its limit.
        window: The aligned ``TimeWindow``.
        settings: Defaults.
        by: The collector of each device, for the words and the mark of a row.
        candidates: The interfaces in the scope of the request.

    Returns:
        tuple: Rows, ``(excluded, excluded total)``, and the candidate count.

    Raises:
        None
    """
    by_id = {s.interface_id: s for s in scan.items}
    window_s = window.duration.total_seconds()
    scores: list[Score] = []
    ranked: list[Interface] = []
    shares: list[Percents] = []
    limits: list[DirectionalCapacity] = []
    excluded: list[tuple[Interface, str]] = []
    for iface in candidates:
        cap, s = capacity_of(iface), by_id.get(iface.id)
        if cap is None or s is None or (s.in_p95_bps is None and s.out_p95_bps is None):
            excluded.append((iface, _why_not(iface, cap is None, s, by)))
            continue
        p_in = None if s.in_p95_bps is None else 100.0 * s.in_p95_bps / cap.inbound.bps
        p_out = None if s.out_p95_bps is None else 100.0 * s.out_p95_bps / cap.outbound.bps
        score = max(p for p in (p_in, p_out) if p is not None)
        scores.append((-score,))
        ranked.append(iface)
        shares.append((p_in, p_out))
        limits.append(cap)
    rows = []
    for rank, n in enumerate(_top(index, scores, ranked, request.limit), start=1):
        iface, cap, (p_in, p_out) = ranked[n], limits[n], shares[n]
        s = by_id[iface.id]
        inbound = p_out is None or (p_in is not None and p_in >= p_out)
        valid = s.in_valid if inbound else s.out_valid
        rows.append(UtilizationRow(
            rank, interface_ref(index, iface), -scores[n][0], "in" if inbound else "out", p_in,
            p_out, s.in_p95_bps, s.out_p95_bps, cap.inbound.bps, cap.inbound.label,
            cap.outbound.bps, cap.outbound.label,
            CoverageView(valid, _expected(index, iface, window_s, settings)),
            *by.mark(iface.device_id),
        ))  # fmt: skip
    return tuple(rows), _left_out(index, excluded), len(candidates)


def _why_not(iface: Interface, no_cap: bool, s: WindowSummary | None, by: ReadBy) -> str:
    """Say why an interface cannot rank by utilization (DASH-005, E.17 #15).

    Args:
        iface: The interface.
        no_cap: It has no utilization denominator.
        s: Its summary, if it had samples.
        by: The collector of each device.

    Returns:
        str: Operator words.

    Raises:
        None
    """
    if no_cap:
        return no_capacity_reason(iface)
    return by.lacking(iface.device_id) if s is None else NO_BASELINE


def error_rows(
    index: CatalogIndex,
    scan: RankingScan,
    request: RankingRequest,
    window: TimeWindow,
    settings: QuerySettings,
    by: ReadBy,
    candidates: Sequence[Interface],
) -> tuple[tuple[ErrorRow, ...], Excluded, int]:
    """Rank by valid error deltas; zero-error interfaces rank at the bottom.

    Args:
        index: The inventory.
        scan: Per-interface summaries, each from one collector.
        request: The ``RankingRequest``, for its limit.
        window: The aligned ``TimeWindow``.
        settings: Defaults.
        by: The collector of each device, for the words and the mark of a row.
        candidates: The interfaces in the scope of the request.

    Returns:
        tuple: Rows, ``(excluded, excluded total)``, and the candidate count.

    Raises:
        None
    """
    by_id = {s.interface_id: s for s in scan.items}
    window_s = window.duration.total_seconds()
    scores: list[Score] = []
    ranked: list[Interface] = []
    excluded: list[tuple[Interface, str]] = []
    for iface in candidates:
        s = by_id.get(iface.id)
        if s is None or s.error_samples == 0:
            excluded.append((iface, NO_BASELINE if s else by.lacking(iface.device_id)))
            continue
        errors = s.in_errors + s.out_errors
        share = per_million(errors, s.packets)
        scores.append((-errors, share is None, -(share or 0.0)))
        ranked.append(iface)
    rows = []
    for rank, n in enumerate(_top(index, scores, ranked, request.limit), start=1):
        iface, s = ranked[n], by_id[ranked[n].id]
        errors = s.in_errors + s.out_errors
        coverage = CoverageView(s.error_samples, _expected(index, iface, window_s, settings))
        rows.append(ErrorRow(rank, interface_ref(index, iface), errors, s.in_errors, s.out_errors,
                             per_million(errors, s.packets), coverage, None, None, None,
                             *by.mark(iface.device_id)))  # fmt: skip
    return tuple(rows), _left_out(index, excluded), len(candidates)


def beside(row: ErrorRow, drops: DropTotals) -> ErrorRow:
    """Put an interface's drops in its row, with the reason for a count that is missing.

    Args:
        row: The ranked row.
        drops: What the window says of its drops.

    Returns:
        ErrorRow: The row.

    Raises:
        None
    """
    counts = (drops.in_discards, drops.out_discards)
    lacks = zip(counts, (drops.in_unsupported, drops.out_unsupported), strict=True)
    reasons = [NOT_SUPPORTED if no else NOT_MEASURED for count, no in lacks if count is None]
    why = None if not reasons else NOT_SUPPORTED if NOT_SUPPORTED in reasons else NOT_MEASURED
    return replace(row, in_discards=counts[0], out_discards=counts[1], discards_reason=why)
