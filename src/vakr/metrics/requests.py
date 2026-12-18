"""API request counts and durations by fixed route group (OBS-004 query latency, E.33).

Every answer of ``vakr-api`` is counted once, by the route group its path
falls in and its status code, and its duration joins that group's summary.
Groups and codes are fixed sets: a path never becomes a label, so a client
asking for a million different URLs adds no series (E.33 #7). A code
outside the set counts as ``other``; a request the client abandoned before
an answer counts as ``none``.

Sign-in failures and throttling are ``group="login"`` with codes ``401``
and ``429``; a full sign-in queue is ``429`` too (E.30).

The slowest recent answers are kept too, for the Health page (E.45 #43):
at most ``SLOWEST_REQUESTS``, each for ``SLOWEST_KEEP_S``, with the route
group, the method, the status, the time, and the duration. Never a path,
a query string, a header, or a body.

Dependencies:
    vakr.metrics.catalog, window: Families and summaries.

Safety:
    Paths are matched, never stored; nothing about the caller is kept.

Example:
    >>> route_group("/api/v1/interfaces/x/history/traffic"), route_group("/devices")
    ('history', 'web')
"""

from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from vakr.logic.window import WINDOW, Summary
from vakr.metrics.catalog import build, summary
from vakr.metrics.catalog_spec import ROUTE_GROUPS, STATUS_CODES
from vakr.metrics.exposition import Family

_PREFIXES = (
    ("/api/v1/metrics", "metrics"),
    ("/api/v1/auth/login", "login"),
    ("/api/v1/auth/", "auth"),
    ("/api/v1/kiosk-tokens", "kiosk"),
    ("/api/v1/health/", "health"),
    ("/api/v1/version", "health"),
    ("/api/v1/exports/", "exports"),
    ("/api/v1/rankings/", "rankings"),
    ("/api/v1/dashboards", "dashboards"),
    ("/api/v1/operations", "operations"),
)
_WINDOW = WINDOW // 4
"""Duration samples kept per group: twelve groups stay under 50,000 floats."""
SLOWEST_REQUESTS = 20
"""Rows of the slowest-requests list (E.45 #43)."""
SLOWEST_KEEP_S = 86_400
"""How long one row stays in that list."""
_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})


@dataclass(frozen=True, slots=True)
class SlowRequest:
    """One slow answer, without anything the caller sent.

    Attributes:
        group: The route group, such as ``history``.
        method: The HTTP method, or ``other``.
        status: The status label, as ``vakr_api_requests_total`` has it.
        at: When the answer ended (UTC).
        seconds: How long it took.
    """

    group: str
    method: str
    status: str
    at: datetime
    seconds: float


def route_group(path: str) -> str:
    """Return the fixed group a request path belongs to.

    Args:
        path: The request path (no query string).

    Returns:
        str: One of ``ROUTE_GROUPS``.

    Raises:
        None
    """
    for prefix, group in _PREFIXES:
        if path.startswith(prefix):
            return group
    if not path.startswith("/api/"):
        return "web"
    if "/history/" in path:
        return "history"
    if path.endswith("/rediscovery"):
        return "operations"
    return "reads"


def status_code(status: int) -> str:
    """Return the label of a status code.

    Args:
        status: The HTTP status; 0 when no answer started.

    Returns:
        str: The code, ``other``, or ``none``.

    Raises:
        None
    """
    if status == 0:
        return "none"
    text = str(status)
    return text if text in STATUS_CODES else "other"


class RequestStats:
    """Counts and durations of the answers one ``vakr-api`` process gave."""

    def __init__(self) -> None:
        """Start with nothing counted.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        self._counts: Counter[tuple[str, str]] = Counter()
        self._durations = {group: Summary(_WINDOW) for group in sorted(ROUTE_GROUPS)}
        self._slowest: list[SlowRequest] = []

    def observe(
        self, path: str, status: int, seconds: float, method: str = "", at: datetime | None = None
    ) -> None:
        """Count one answer, and keep it when it is among the slowest.

        Args:
            path: The request path.
            status: Its status (0 when the client went away first).
            seconds: How long it took.
            method: The HTTP method.
            at: When it ended; now by default.

        Returns:
            None

        Raises:
            None
        """
        group, code = route_group(path), status_code(status)
        self._counts[group, code] += 1
        self._durations[group].observe(seconds)
        verb = method if method in _METHODS else "other"
        entry = SlowRequest(group, verb, code, at or datetime.now(UTC), seconds)
        kept = self.slowest(entry.at)
        if len(kept) < SLOWEST_REQUESTS or seconds > kept[-1].seconds:
            kept = (*kept, entry)
        self._slowest = sorted(kept, key=lambda e: -e.seconds)[:SLOWEST_REQUESTS]

    def slowest(self, now: datetime) -> tuple[SlowRequest, ...]:
        """Return the slowest answers of the last ``SLOWEST_KEEP_S``, slowest first.

        Args:
            now: The current time (UTC).

        Returns:
            tuple[SlowRequest, ...]: At most ``SLOWEST_REQUESTS``.

        Raises:
            None
        """
        cutoff = now - timedelta(seconds=SLOWEST_KEEP_S)
        return tuple(e for e in self._slowest if e.at >= cutoff)

    def families(self) -> list[Family]:
        """Return the request families.

        Args:
            None

        Returns:
            list[Family]: Counts and duration summaries; groups never asked are absent.

        Raises:
            None
        """
        counts = build("vakr_api_requests_total",
                       ((key, n) for key, n in sorted(self._counts.items())))  # fmt: skip
        rows = (((g,), s.quantiles()) for g, s in self._durations.items())
        durations = summary("vakr_api_request_duration_seconds", rows)
        return [counts, durations]
