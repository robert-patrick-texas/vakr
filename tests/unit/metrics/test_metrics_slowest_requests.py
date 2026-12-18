"""The API's slowest recent requests for the Health page (OBS-004, E.45 #43).

Dependencies:
    vakr.metrics.requests.

Example:
    $ uv run pytest tests/unit/metrics/test_metrics_slowest_requests.py
"""

from datetime import UTC, datetime, timedelta

from vakr.metrics.requests import SLOWEST_REQUESTS, RequestStats

T0 = datetime(2026, 10, 1, tzinfo=UTC)


def test_obs004_slowest_are_bounded_recent_and_hold_no_path() -> None:
    """OBS-004, E.45 #43: at most 20, slowest first, 24 h each; no path or query string kept.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    stats = RequestStats()
    path = "/api/v1/search?q=word-abc123"
    for i in range(50):
        stats.observe(path, 200, i / 100, "GET", T0 + timedelta(seconds=i))
    stats.observe("/api/v1/devices", 500, 9.0, "BREW", T0)
    found = stats.slowest(T0 + timedelta(hours=1))
    assert len(found) == SLOWEST_REQUESTS
    assert found[0].seconds == 9.0
    assert (found[0].method, found[0].status, found[0].group) == ("other", "500", "reads")
    assert [r.seconds for r in found] == sorted((r.seconds for r in found), reverse=True)
    assert "word" not in repr(found)
    assert "search" not in repr(found)
    assert stats.slowest(T0 + timedelta(days=2)) == ()
