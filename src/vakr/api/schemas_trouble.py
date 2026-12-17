"""Response shapes for collector trouble and the self-checks (OBS-002, OPS-001, E.44).

``GET /api/v1/trouble`` answers with each local collector's state and the
reasons for it, and the recent-problems list; ``GET /api/v1/health/checks``
answers with every check of ``vakr check health``. Like every shape in
``vakr.api.schemas``, these are explicit allowlists (API-004).

Dependencies:
    dataclasses: The shapes; FastAPI derives the OpenAPI schemas from them.

Safety:
    Device names, kind codes, counts, and check sentences; no addresses or secrets.

Example:
    >>> ProblemOut(datetime.min, "stack-1.example.net", "snmp_stage2 X", 1).count
    1
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from vakr.api.schemas import CheckInfo


@dataclass(frozen=True, slots=True)
class CollectorTrouble:
    """One collector's own account of its state.

    Attributes:
        collector_id: The collector.
        state: ``healthy``, ``degraded``, ``overloaded``, or ``unavailable``.
        reasons: Why it is not healthy, with counts; empty when healthy.
        reported_at: When the collector wrote it.
    """

    collector_id: UUID
    state: str
    reasons: tuple[str, ...]
    reported_at: datetime


@dataclass(frozen=True, slots=True)
class ProblemOut:
    """One recent problem.

    Attributes:
        at: When it was last seen.
        device: The device's name.
        what: What failed: a step and exception type, or a fault code.
        count: Times seen since it entered the list.
    """

    at: datetime
    device: str
    what: str
    count: int


@dataclass(frozen=True, slots=True)
class TroubleInfo:
    """``GET /api/v1/trouble``: the collectors on this node, and their recent problems.

    Attributes:
        collectors: Each local collector's state and reasons.
        problems: The latest problems, newest first (E.44 #15).
    """

    collectors: tuple[CollectorTrouble, ...]
    problems: tuple[ProblemOut, ...]


@dataclass(frozen=True, slots=True)
class ChecksInfo:
    """``GET /api/v1/health/checks``: every check of ``vakr check health`` but ``api``.

    Attributes:
        status: The worst status: ``OK``, ``WARNING``, ``CRITICAL``, or ``UNKNOWN``.
        checks: Each check's name, status, and sentence.
    """

    status: str
    checks: tuple[CheckInfo, ...]
