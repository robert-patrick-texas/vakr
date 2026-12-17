"""Collector trouble and the self-checks over the API (OBS-002, OBS-006, OPS-001, E.44 #15, #18).

``GET /api/v1/trouble`` (operator) answers each local collector's state and
reasons and the problems, newest first; ``GET /api/v1/health/checks`` (admin)
answers every check but ``api``. The role checks are in ``test_api_authz``.

Dependencies:
    pytest; tests.unit.api.api_testkit.

Example:
    $ uv run pytest tests/unit/api/test_api_trouble.py
"""

import pytest

from tests.unit.api.api_testkit import ApiKit
from vakr.api import routes_trouble
from vakr.app.collector.problems import PROBLEM_HOURS, Problem, TroubleReport
from vakr.domain.timestamps import from_epoch_us, to_epoch_us
from vakr.domain.users import Role
from vakr.health import registry
from vakr.health.api_check import check_api
from vakr.health.collector_check import STALE_S
from vakr.health.model import CheckResult, Status

CID = "0190a3c4-0000-7000-8000-0000000000c1"
KILLED = "0190a3c4-0000-7000-8000-0000000000c2"


@pytest.fixture
def kit() -> ApiKit:
    """Build one app.

    Args:
        None

    Returns:
        ApiKit: The kit.

    Raises:
        None
    """
    return ApiKit.create()


def test_obs006_trouble_answers_reasons_and_problems_newest_first(
    kit: ApiKit, monkeypatch: pytest.MonkeyPatch
) -> None:
    """OBS-006, OBS-002, E.44 #15: an operator reads the reasons and the fresh problems.

    A collector killed without a clean stop leaves its last state in its
    file. Past ``STALE_S`` that state is not current, as ``vakr check
    health`` takes it, so it gets no line; its fresh problems still show.

    Args:
        kit: The API kit.
        monkeypatch: Serves the collector's report.

    Returns:
        None

    Raises:
        None
    """
    now = to_epoch_us(kit.fleet.clock.now_utc())
    stale = now - PROBLEM_HOURS * 3_600_000_000 - 1  # a stopped collector's file keeps it
    problems = (Problem(now - 1, "stack-1.example.net", "snmp_stage2 ValidationError", 3),
                Problem(now - 2, "edge-2.example.net", "snmp_transport", 1),
                Problem(stale, "old-3.example.net", "snmp_transport", 1))  # fmt: skip
    report = TroubleReport(CID, now, "degraded", ("stopping",), problems[::-1])
    late = (Problem(now - 3, "edge-3.example.net", "snmp_session", 2),)
    killed = TroubleReport(KILLED, now - int(STALE_S * 1_000_000) - 1, "degraded",
                           ("spool critical (91% full)",), late)  # fmt: skip
    monkeypatch.setattr(routes_trouble, "read_reports", lambda: [report, killed])
    kit.add_user("olga", Role.OPERATOR)
    client = kit.client()
    assert kit.login(client, "olga").status_code == 200
    body = client.get("/api/v1/trouble").json()
    at = from_epoch_us(now).isoformat().replace("+00:00", "Z")
    assert body["collectors"] == [{"collector_id": CID, "state": "degraded",
                                   "reasons": ["stopping"], "reported_at": at}]  # fmt: skip
    assert [(p["device"], p["what"], p["count"]) for p in body["problems"]] == [
        ("stack-1.example.net", "snmp_stage2 ValidationError", 3),
        ("edge-2.example.net", "snmp_transport", 1),
        ("edge-3.example.net", "snmp_session", 2),
    ]


def test_ops001_checks_answer_every_check_but_api(
    kit: ApiKit, monkeypatch: pytest.MonkeyPatch
) -> None:
    """OPS-001, E.44 #18: an admin reads every check with its status and sentence, not ``api``.

    Args:
        kit: The API kit.
        monkeypatch: Replaces the checks.

    Returns:
        None

    Raises:
        None
    """

    def check_spool() -> CheckResult:
        """Warn, as a spool that falls behind would.

        Args:
            None

        Returns:
            CheckResult: A warning.

        Raises:
            None
        """
        return CheckResult("spool", Status.WARNING, "ingestion behind")

    monkeypatch.setattr(registry, "CHECKS", (check_api, check_spool))
    kit.add_user("adam", Role.ADMIN)
    client = kit.client()
    assert kit.login(client, "adam").status_code == 200
    body = client.get("/api/v1/health/checks").json()
    assert body == {"status": "WARNING",
                    "checks": [{"name": "spool", "status": "WARNING",
                                "detail": "ingestion behind"}]}  # fmt: skip
