"""Collector trouble and the self-checks for the web UI (OBS-002, OPS-001, E.44).

- ``GET /api/v1/trouble`` (operator): each collector on this node with a
  current report (at most ``STALE_S`` old, as ``vakr check health`` takes
  it), its state and the reasons for it, and the recent-problems list
  (device, what failed, when), newest first, at most ``PROBLEM_ROWS`` rows.
  Both come from the collectors' ``trouble.json``; a partner position's
  trouble is on its own node.
- ``GET /api/v1/health/checks`` (admin): every check of ``vakr check
  health`` with its status and sentence, run as the API's account. The
  ``api`` check is left out: this answer already shows the API answers.

Collector trouble is the collector's condition, never a device's (invariant 2).

Dependencies:
    fastapi: Routing.
    vakr.health: The checks and the ``trouble.json`` reader.

Safety:
    Read-only. No raw journal: reasons and problems are the collector's
    own short texts, and check sentences carry no secrets.

Example:
    >>> [r.path for r in router.routes]
    ['/trouble', '/health/checks']
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from vakr.api.context import ApiContext, call, get_context
from vakr.api.principals import Admin, Viewer
from vakr.api.responses import view_response
from vakr.api.schemas import CheckInfo
from vakr.api.schemas_trouble import ChecksInfo, CollectorTrouble, ProblemOut, TroubleInfo
from vakr.app.collector.problems import PROBLEM_ROWS, recent
from vakr.domain.timestamps import from_epoch_us, to_epoch_us
from vakr.health import registry
from vakr.health.api_check import check_api
from vakr.health.collector_check import STALE_S, read_reports
from vakr.health.model import worst

router = APIRouter(tags=["health"])
Context = Annotated[ApiContext, Depends(get_context)]


def trouble_info(now_us: int) -> TroubleInfo:
    """Read every local collector's report (blocking).

    Args:
        now_us: Current time; a stopped collector's old problems are left out.

    Returns:
        TroubleInfo: The collectors with a current report, and the problems
        of the last ``PROBLEM_HOURS``, newest first. A killed collector's
        last state is not its current one, so a report older than
        ``STALE_S`` gives no collector line.

    Raises:
        ValidationError: If the ``[spool]`` settings are invalid.
        OSError: If the configuration cannot be read.
    """
    reports = read_reports()
    problems = recent((p for r in reports for p in r.problems), now_us)
    current = [r for r in reports if now_us - r.taken_us <= STALE_S * 1_000_000]
    return TroubleInfo(
        tuple(CollectorTrouble(UUID(r.collector_id), r.state, r.reasons,
                               from_epoch_us(r.taken_us)) for r in current),
        tuple(ProblemOut(from_epoch_us(p.at_us), p.device, p.what, p.count)
              for p in problems[:PROBLEM_ROWS]),
    )  # fmt: skip


@router.get("/trouble", response_model=TroubleInfo, summary="Collector reasons and problems")
async def trouble(_: Viewer, context: Context) -> JSONResponse:
    """Return each local collector's state, its reasons, and the recent problems.

    Args:
        _: The caller (operator or admin).
        context: The API's clock.

    Returns:
        JSONResponse: ``TroubleInfo``.

    Raises:
        None
    """
    return view_response(await call(trouble_info, to_epoch_us(context.clock.now_utc())))


def checks_info() -> ChecksInfo:
    """Run every check but ``api`` (blocking).

    Args:
        None

    Returns:
        ChecksInfo: The worst status and each result.

    Raises:
        None
    """
    results = registry.run_checks(tuple(c for c in registry.CHECKS if c is not check_api))
    rows = tuple(CheckInfo(r.name, r.status.name, r.summary) for r in results)
    return ChecksInfo(worst(results).name, rows)


@router.get("/health/checks", response_model=ChecksInfo, summary="Self-checks (admin)")
async def checks(_: Admin) -> JSONResponse:
    """Return every check of ``vakr check health`` with its status and sentence.

    Args:
        _: The caller (admin).

    Returns:
        JSONResponse: ``ChecksInfo``.

    Raises:
        None
    """
    return view_response(await call(checks_info))
