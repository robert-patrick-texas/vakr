"""Settings and bounds of the current-state query services (Appendix E.29, E.19).

The query services need a few collection defaults to judge evidence the
way the collector produced it: the default poll interval and reachability
strategy for devices without their own (E.25), and the ICMP thresholds that
name *why* a device is impaired (E.1). Everything else here is a bound, so
a large inventory can slow a refresh but never exhaust memory (rule:
every query is bounded).

Dependencies:
    vakr.config: The effective configuration and option catalog.
    vakr.query.zone, vakr.query.text: The master time zone (ADR-039).
    vakr.logic.icmp, vakr.logic.status: ICMP policy and restart window.
    vakr.scheduler.hashing: The local collector's name, resolved as the collector does.

Safety:
    Reads configuration only; never secrets.

Example:
    >>> s = QuerySettings()
    >>> s.default_interval_s, s.strategy.value, s.limits.max_devices
    (60, 'icmp_gated', 5000)
"""

from dataclasses import dataclass, field
from datetime import timedelta, tzinfo
from pathlib import Path
from typing import TYPE_CHECKING, Any

from vakr.config import project
from vakr.config.loader import ConfigError, EffectiveConfig, load_effective_config
from vakr.domain.enums import ReachabilityStrategy
from vakr.domain.errors import ValidationError
from vakr.domain.paging import DEFAULT_PAGE_LIMIT, MAX_INTERFACES, MAX_PAGE_LIMIT
from vakr.domain.state import DEFAULT_FRESHNESS, FreshnessRule
from vakr.lifecycle.configmerge import known_zone, parse_duration
from vakr.logic.icmp import DEFAULT_POLICY, IcmpPolicy
from vakr.logic.lifecycle_model import STALE_AFTER
from vakr.logic.status import RECENT_RESTART_WINDOW_S
from vakr.paths import InstallPaths
from vakr.query.text import display_zone
from vakr.query.zone import DEFAULT_ZONE, zone_name
from vakr.scheduler.hashing import resolve_collector_name

if TYPE_CHECKING:
    from vakr.ingest.settings import SpoolSettings  # at run time, see ``_spool``

DEFAULT_REFRESH_S = 10.0
"""``tui.refresh_interval`` default (E.29)."""
MIN_REFRESH_S = 2.0
MAX_REFRESH_S = 600.0


@dataclass(frozen=True, slots=True)
class QueryLimits:
    """How much one list or detail view reads (E.29, E.19).

    Attributes:
        page_default: Device-list page size when none is asked for.
        page_max: Largest device-list page.
        max_devices: Devices one list reads; more are reported as truncated.
        max_sites: Sites, and regions, one list reads (E.26, E.41).
        max_interfaces_counted: Interfaces scanned for the list's counts.
        max_device_interfaces: Interfaces one device view reads.
        restart_history: SNMP observations read to find a recent restart.
    """

    page_default: int = DEFAULT_PAGE_LIMIT
    page_max: int = MAX_PAGE_LIMIT
    max_devices: int = 5_000
    max_sites: int = 10_000
    max_interfaces_counted: int = MAX_INTERFACES
    max_device_interfaces: int = 2_000
    restart_history: int = 500


@dataclass(frozen=True, slots=True)
class QuerySettings:
    """What the query services need from configuration.

    Attributes:
        default_interval_s: ``polling.default_interval`` in seconds.
        strategy: ``polling.reachability_strategy``.
        icmp_policy: ICMP thresholds, for the "Packet loss / High latency" label.
        restart_window_s: How long a detected restart keeps a device amber.
        stale_after: ``lifecycle.stale_after``: a port without traffic for so long is no
            concern when it is down (E.6, E.56).
        freshness: The freshness rule, ``freshness.*`` (E.3, TIME-006).
        timezone: ``time.timezone``, the master time zone (ADR-039).
        limits: Read bounds.
        local_collector: This node's collector name (``scheduler.collector_name``,
            else the short host name); empty when unknown. Traffic graphs and
            rankings default to it (27.5 #6).
        spool: This node's ``[spool]`` settings: where its collectors keep their spools,
            whose status names refused writes in the views (E.50); ``None`` when unknown.
    """

    default_interval_s: int = 60
    strategy: ReachabilityStrategy = ReachabilityStrategy.ICMP_GATED
    icmp_policy: IcmpPolicy = DEFAULT_POLICY
    restart_window_s: float = RECENT_RESTART_WINDOW_S
    stale_after: timedelta = STALE_AFTER
    freshness: FreshnessRule = DEFAULT_FRESHNESS
    timezone: str = DEFAULT_ZONE
    limits: QueryLimits = field(default_factory=QueryLimits)
    local_collector: str = ""
    spool: SpoolSettings | None = None


def _get(config: EffectiveConfig, key: str) -> Any:
    """Read one option, falling back to its catalog default (CFGM-001).

    Args:
        config: Effective configuration.
        key: Dotted option key.

    Returns:
        Any: The configured value, or the packaged default.

    Raises:
        KeyError: If the catalog does not declare ``key``.
    """
    option = project.catalog().option(key)
    if option is None:
        raise KeyError(key)
    return config.get(key, option.default)


def settings_from_config(config: EffectiveConfig, hostname: str | None = None) -> QuerySettings:
    """Build query settings from the effective configuration.

    Args:
        config: Effective configuration, validated by the catalog.
        hostname: This host's name, to resolve an empty ``scheduler.collector_name``
            as the collector does (SCHED-001); ``None`` leaves the local
            collector unknown unless it is configured.

    Returns:
        QuerySettings: The settings; ``icmp.impaired_rtt_ms = 0`` means off.

    Raises:
        ValueError: If a value is outside what the ICMP policy accepts
            (only possible with an unvalidated configuration).
    """
    rtt_ms = float(_get(config, "icmp.impaired_rtt_ms"))
    policy = IcmpPolicy(float(_get(config, "icmp.impaired_loss_percent")), rtt_ms or None)
    configured = str(_get(config, "scheduler.collector_name")).strip()
    try:
        local = resolve_collector_name(configured, hostname) if hostname else configured
    except ValueError:
        local = configured
    return QuerySettings(
        default_interval_s=int(parse_duration(_get(config, "polling.default_interval"))),
        strategy=ReachabilityStrategy(_get(config, "polling.reachability_strategy")),
        icmp_policy=policy,
        stale_after=timedelta(seconds=parse_duration(_get(config, "lifecycle.stale_after"))),
        freshness=freshness_from_config(config),
        timezone=str(_get(config, "time.timezone")),
        local_collector=local,
        spool=_spool(config),
    )


def freshness_from_config(config: EffectiveConfig) -> FreshnessRule:
    """Read the freshness rule's settings (TIME-006, E.3).

    Args:
        config: Effective configuration.

    Returns:
        FreshnessRule: ``freshness.stale_multiplier`` and ``freshness.min_margin``.

    Raises:
        ValueError: If a value is outside the rule's range (only with an
            unvalidated configuration).
    """
    return FreshnessRule(float(_get(config, "freshness.stale_multiplier")),
                         parse_duration(_get(config, "freshness.min_margin")))  # fmt: skip


def _spool(config: EffectiveConfig) -> SpoolSettings | None:
    """Read the ``[spool]`` settings as the collector does (E.50).

    Args:
        config: Effective configuration.

    Returns:
        SpoolSettings | None: The settings; ``None`` when they are invalid.

    Raises:
        None
    """
    from vakr.ingest.settings import SpoolSettings  # the ingest package imports vakr.config

    try:
        return SpoolSettings.from_config(config, InstallPaths.from_environment())
    except ValidationError:
        return None


def refresh_from_config(config: EffectiveConfig) -> float:
    """Read ``tui.refresh_interval`` in seconds.

    Args:
        config: Effective configuration.

    Returns:
        float: Seconds between TUI refreshes.

    Raises:
        ValueError: If the value is not a duration.
    """
    return parse_duration(_get(config, "tui.refresh_interval"))


def zone_from_config(config: EffectiveConfig) -> str:
    """Read the master time zone's name (TIME-002, TIME-003, ADR-039).

    Args:
        config: Effective configuration; one without the key gives the default.

    Returns:
        str: An IANA zone name; the default zone when the configured one is
        not an IANA zone on this host.

    Raises:
        None
    """
    return zone_name(str(_get(config, "time.timezone")))


def config_zone(config: EffectiveConfig, problem: str | None = None) -> tuple[tzinfo, str | None]:
    """Return the master time zone, and why it may not be the zone the operator meant.

    Args:
        config: Effective configuration.
        problem: Why the configuration may be incomplete; ``None`` when it
            loaded cleanly.

    Returns:
        tuple[tzinfo, str | None]: The zone, and the problem to warn about,
        or ``None``. A ``time.timezone`` that is not an IANA zone is such a
        problem; the zone is then the default one, America/New_York.

    Raises:
        None
    """
    configured = config.get("time.timezone")
    if configured is not None and not known_zone(str(configured)):
        problem = "time.timezone is not an IANA time zone"
    return display_zone(zone_from_config(config)), problem


def read_zone(config_dir: Path) -> tuple[tzinfo, str | None]:
    """Read the master time zone from the operator files, leniently (ADR-039).

    Commands use it, so a broken file never stops a listing; services load
    strictly and use ``zone_from_config``. Every failure gives the one
    fallback, the default zone.

    Args:
        config_dir: The operator files.

    Returns:
        tuple[tzinfo, str | None]: As ``config_zone``; the problem also
        covers files that cannot be read or that have problems.

    Raises:
        None
    """
    try:
        config = load_effective_config(config_dir, strict=False)
    except (ConfigError, OSError) as exc:
        reason = str(exc).partition("\n")[0]
        return config_zone(EffectiveConfig({}), f"cannot read the configuration ({reason})")
    return config_zone(config, "the configuration has problems" if config.issues else None)
