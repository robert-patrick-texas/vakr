"""The ordered list of self-checks run by ``vakr doctor`` and ``vakr check health``.

New subsystems add their check function to ``CHECKS`` here, explicitly, so a
reviewer can see in one place everything that can turn vakr's own health
amber or red. Each check is a zero-argument callable returning a
``CheckResult``; a check that raises is reported as UNKNOWN rather than
crashing the command, because a monitoring plugin that dies prints nothing
useful to the on-call engineer. One that this account may not read a file for says
so, and what to do (E.73 #4).

Dependencies:
    vakr.health.model: Result types and Nagios rendering.
    vakr.version: Reports which release is running.

Safety:
    Checks run with the caller's privileges and must be read-only.

Example:
    >>> results = run_checks()
    >>> results[0].name
    'version'
"""

import platform
from collections.abc import Callable

from vakr.adapters.icmp.health import check_icmp
from vakr.adapters.sqlite.metadata.health import check_metadata_db
from vakr.adapters.sqlite.telemetry.health import check_telemetry_db
from vakr.config.health import check_config
from vakr.credentials.health import check_credentials
from vakr.health.access import refused
from vakr.health.api_check import check_api
from vakr.health.collector_check import check_collector
from vakr.health.lifecycle_checks import check_tls_policy, check_trusted_cas, check_update
from vakr.health.model import CheckResult, Status
from vakr.health.next_start import check_next_start
from vakr.health.ranking_check import check_rankings
from vakr.health.replication_check import check_replication
from vakr.health.rollup_check import check_rollups
from vakr.health.service_check import check_services
from vakr.health.source_check import check_source
from vakr.health.spool_check import check_spool
from vakr.health.time_check import check_time_sync
from vakr.version import UNKNOWN_VERSION, get_version

type Check = Callable[[], CheckResult]


def check_version() -> CheckResult:
    """Report the running vakr version so dashboards show what is deployed.

    Args:
        None

    Returns:
        CheckResult: OK with the version, or UNKNOWN when package metadata is
        missing (vakr running from an unbuilt checkout).

    Raises:
        None
    """
    current = get_version()
    if current == UNKNOWN_VERSION:
        return CheckResult("version", Status.UNKNOWN, "package metadata not found")
    return CheckResult("version", Status.OK, f"vakr {current}")


def check_python() -> CheckResult:
    """Report the interpreter vakr runs on (the bundled one in production).

    Args:
        None

    Returns:
        CheckResult: Always OK; the value helps confirm the packaged runtime.

    Raises:
        None
    """
    return CheckResult("python", Status.OK, f"Python {platform.python_version()}")


CHECKS: tuple[Check, ...] = (
    check_version,
    check_python,
    check_time_sync,
    check_services,
    check_update,
    check_config,
    check_credentials,
    check_next_start,
    check_trusted_cas,
    check_tls_policy,
    check_metadata_db,
    check_icmp,
    check_spool,
    check_collector,
    check_telemetry_db,
    check_rollups,
    check_rankings,
    check_api,
    check_replication,
    check_source,
)


HOST_CHECKS: frozenset[str] = frozenset({"icmp", "credentials"})
"""Checks of what no release changes, so rolling an update back cannot fix it (UPD-006, E.14).

The start check judges the credentials for a collector that runs."""


def run_checks(checks: tuple[Check, ...] | None = None) -> tuple[CheckResult, ...]:
    """Evaluate every check, converting unexpected exceptions into UNKNOWN.

    Args:
        checks: Check callables to run, in display order; ``None`` runs
            ``CHECKS`` as it is at call time.

    Returns:
        tuple[CheckResult, ...]: One result per check, in the same order.

    Raises:
        None
    """
    results: list[CheckResult] = []
    for check in CHECKS if checks is None else checks:
        name = getattr(check, "__name__", "check").removeprefix("check_")
        try:
            results.append(check())
        except PermissionError as exc:
            results.append(refused(name, exc) or _failed(name, exc))
        # A failing check must still produce plugin output; the exception type
        # (never its message, which could echo data) tells the operator why.
        except Exception as exc:  # noqa: BLE001
            results.append(_failed(name, exc))
    return tuple(results)


def _failed(name: str, exc: Exception) -> CheckResult:
    """Report a check that raised.

    Args:
        name: The check's name.
        exc: What it raised.

    Returns:
        CheckResult: UNKNOWN, with the type of the exception.

    Raises:
        None
    """
    return CheckResult(name, Status.UNKNOWN, f"check failed internally ({type(exc).__name__})")
