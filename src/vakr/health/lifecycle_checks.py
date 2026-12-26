"""Self-health checks for update outcome, trusted CAs, and TLS policy (UPD-006, EGRESS-006/007).

``vakr check health`` runs every minute from CheckMK/Nagios, so these checks
read only local state: the last update record, the extra CA certificates,
and the configuration. They live in ``vakr.health`` rather than beside their
CLI commands so the health registry never imports the CLI layer. The
strict X.509 option is interpreted here once, for the check and for the
commands that build outbound HTTPS settings.

Dependencies:
    vakr.lifecycle.update.state: Reads the last self-update record.
    vakr.health.service_check: Whether the update timer's last run failed.
    vakr.lifecycle.egress.expiry: Summarises CA certificate expiry.
    vakr.config.loader: Reads ``network.tls_strict_x509`` and ``time.timezone``.
    vakr.paths: Locates the state, CA, and configuration directories.
    vakr.query: Shows the update record's UTC time in the master time zone (ADR-039).

Safety:
    No network I/O and no writes; summaries never include secrets.

Example:
    >>> check_trusted_cas().name
    'trusted_cas'
"""

from datetime import UTC, datetime

from vakr.config.loader import EffectiveConfig, load_effective_config
from vakr.health.access import refused
from vakr.health.model import CheckResult, PerfDatum, Status
from vakr.health.service_check import failed_daily_run
from vakr.lifecycle.egress.expiry import expiry_report
from vakr.lifecycle.update.state import StateError, load_state
from vakr.paths import InstallPaths
from vakr.query.settings import zone_from_config
from vakr.query.text import display_zone, shown
from vakr.query.zone import DEFAULT_ZONE

_SEVERITY = {"ok": Status.OK, "warning": Status.WARNING, "critical": Status.CRITICAL}
STRICT_X509_OPTION = "network.tls_strict_x509"
"""Option that relaxes only the strict X.509 profile when false (EGRESS-007)."""


def strict_x509_enabled(config: EffectiveConfig) -> bool:
    """Return whether outbound HTTPS enforces the strict X.509 profile.

    Args:
        config: Effective configuration.

    Returns:
        bool: ``False`` only for an explicit boolean ``false``; anything
        else, including a missing or invalid value, keeps the profile on.

    Raises:
        None
    """
    return config.get(STRICT_X509_OPTION, True) is not False


def check_update() -> CheckResult:
    """Health check: the last update attempt and the daily run (UPD-006); no network I/O.

    A daily run can fail without a record of it, such as when GitHub cannot
    be reached. The node then stays on its release unseen, so that is a
    WARNING too, until a run succeeds.

    Args:
        None

    Returns:
        CheckResult: WARNING for an unfinished installation, and after a
        failed or refused update, an unreadable record, or a failed run of
        the update timer; otherwise OK.

    Raises:
        None
    """
    last = _last_update()
    if todo := unfinished_installation():
        return CheckResult("update", Status.WARNING, f"{todo}; {last.summary}")
    if last.status is Status.OK and (failure := failed_daily_run()):
        return CheckResult("update", Status.WARNING, f"{last.summary}; {failure}")
    return last


def unfinished_installation() -> str | None:
    """Say how to finish an installation that the package's script could not (E.14 decision 8).

    Args:
        None

    Returns:
        str | None: The sentence, or ``None`` when the installation is finished.

    Raises:
        None
    """
    try:
        command = InstallPaths.from_environment().unfinished.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return f"the installation is not finished; run `sudo {command}`"


def _last_update() -> CheckResult:
    """Judge the record of the last update attempt.

    Args:
        None

    Returns:
        CheckResult: WARNING after a failed or refused update or an
        unreadable record; otherwise OK.

    Raises:
        None
    """
    paths = InstallPaths.from_environment()
    state_file = paths.update_dir / "update-state.json"
    # Until the first self-update of this release moves it, an older release's record is
    # still beside the databases; it is only displayed here, never acted on.
    legacy = paths.state_dir / "update-state.json"
    if not state_file.exists() and legacy.exists():
        state_file = legacy
    try:
        state = load_state(state_file)
    except StateError:
        return CheckResult("update", Status.WARNING, f"cannot read {state_file}")
    if state.result == "never":
        return CheckResult("update", Status.OK, "never updated")
    try:
        zone = display_zone(zone_from_config(load_effective_config(paths.config_dir, strict=False)))
    except OSError, ValueError:
        zone = display_zone(DEFAULT_ZONE)  # a broken file is the config check's to report
    when = shown(state.at, zone)
    summary = f"last update {state.result} {state.from_version} -> {state.to_version} at {when}"
    if state.result in {"failed", "refused"}:
        return CheckResult("update", Status.WARNING, f"{summary}: {state.message[:160]}")
    return CheckResult("update", Status.OK, summary)


def check_trusted_cas() -> CheckResult:
    """Health check: trusted CA expiry (EGRESS-006); no network I/O.

    Args:
        None

    Returns:
        CheckResult: CRITICAL if a CA has expired, WARNING if one expires
        within 30 days or is unreadable, otherwise OK.

    Raises:
        None
    """
    report = expiry_report(InstallPaths.from_environment().ca_dir, datetime.now(UTC))
    days = report.min_days_left
    perf = () if days is None else (PerfDatum("ca_min_days_left", days),)
    return CheckResult("trusted_cas", _SEVERITY[report.severity], report.summary, perf)


def check_tls_policy() -> CheckResult:
    """Health check: WARNING while the strict X.509 profile is relaxed (EGRESS-007).

    Reads the configuration only; no network I/O.

    Args:
        None

    Returns:
        CheckResult: WARNING when ``network.tls_strict_x509 = false``,
        UNKNOWN when the configuration cannot be read, otherwise OK.

    Raises:
        None
    """
    config_dir = InstallPaths.from_environment().config_dir
    try:
        config = load_effective_config(config_dir, strict=False)
    except (OSError, ValueError) as exc:
        why = f"cannot read {config_dir}: {type(exc).__name__}"
        return refused("tls_policy", exc) or CheckResult("tls_policy", Status.UNKNOWN, why)
    if strict_x509_enabled(config):
        return CheckResult(
            "tls_policy", Status.OK, "strict X.509 profile enforced for outbound HTTPS"
        )
    summary = (
        f"strict X.509 checks relaxed for outbound HTTPS ({STRICT_X509_OPTION} = false); "
        "certificate and host name verification still apply"
    )
    return CheckResult("tls_policy", Status.WARNING, summary)
