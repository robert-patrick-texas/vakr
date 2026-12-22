"""Configuration reload on SIGHUP: validate, apply live options, keep the rest (CONF-003).

``systemctl reload vakr-collector`` sends SIGHUP. The collector loads the
candidate configuration strictly; if it is invalid, the reload is refused,
the reason is logged, and the running configuration stays in force, so a
typo never stops collection (TEST-008). A valid candidate's ``live``
options take effect at once: ICMP probing and thresholds, SNMP timeouts and
sizes, rediscovery and re-probe intervals, the ``[rates]`` limits, and the
``[polling]`` defaults (followed by a re-plan).

Options marked ``restart`` in the catalog, such as ``scheduler.workers`` or
the retention, keep the value the collector runs with until a restart. That
is how a reload refuses a destructive change (CONF-010, E.55): no ``live``
option deletes stored data, and the rest waits for a person's restart. The
log names each changed option, as applied or as waiting for a restart.

The options and the rules of ``policies.toml`` change together or not at all
(CFG-003, E.55 #1): a file with an invalid rule refuses the whole reload.

Dependencies:
    vakr.config.project: The option catalog, and the options that changed.
    vakr.app.collector.preflight: Strict loading, and the words of a refusal.

Safety:
    Messages name option keys, never their values.

Example:
    >>> reload_text(("icmp.probes",), ("scheduler.workers",))
    'configuration reloaded; applied: icmp.probes; needs a restart: scheduler.workers'
"""

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING

from vakr.app.collector import preflight
from vakr.app.collector.derive import RateSettings
from vakr.app.collector.inventory import reload_inventory
from vakr.app.collector.policy_audit import audit_policy
from vakr.collectors.icmp.settings import IcmpSettings
from vakr.collectors.icmp.settings import settings_from_config as icmp_settings
from vakr.collectors.snmp.config import SnmpConfig, snmp_config
from vakr.config import project
from vakr.config.loader import EffectiveConfig
from vakr.domain.errors import ValidationError
from vakr.lifecycle.configmerge import LoadResult
from vakr.policy.errors import PolicyError
from vakr.scheduler.settings import SchedulerSettings
from vakr.scheduler.settings import settings_from_config as scheduler_settings

if TYPE_CHECKING:
    from vakr.app.collector.service import CollectorService

_LOG = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Reloaded:
    """The configuration in force after a reload, and the settings built from it.

    Attributes:
        config: From ``in_force``.
        scheduler: Its scheduler settings.
        icmp: Its ICMP settings.
        snmp: Its SNMP settings.
        rates: Its rate limits.
        applied: Keys of the changed options that take effect now, in catalog order.
        waiting: Keys of the options that wait for a restart, in catalog order.
    """

    config: EffectiveConfig
    scheduler: SchedulerSettings
    icmp: IcmpSettings
    snmp: SnmpConfig
    rates: RateSettings
    applied: tuple[str, ...]
    waiting: tuple[str, ...]


def in_force(old: EffectiveConfig, new: EffectiveConfig) -> EffectiveConfig:
    """Take the candidate's ``live`` options, and keep the running ``restart`` ones.

    So nothing that reads the configuration later, such as a peer's pull from
    its primary, uses a ``restart`` option early, and each later reload still
    names it as waiting (CONF-010).

    Args:
        old: The configuration in force.
        new: The candidate, already loaded strictly.

    Returns:
        EffectiveConfig: What the collector runs with after the reload.

    Raises:
        None
    """
    options = project.catalog().options
    values = {o.key: (old if o.reload == "restart" else new).get(o.key) for o in options}
    return EffectiveConfig(LoadResult(values).nested())


def reload_text(applied: Sequence[str], waiting: Sequence[str]) -> str:
    """Say what a reload did, by option key (CONF-010).

    Args:
        applied: Keys of the options that took effect.
        waiting: Keys of the options that wait for a restart.

    Returns:
        str: One line, bounded by the option catalog (E.55 #2).

    Raises:
        None
    """
    named = {"applied": applied, "needs a restart": waiting}
    parts = [f"{what}: {', '.join(keys)}" for what, keys in named.items() if keys]
    return f"configuration reloaded; {'; '.join(parts) or 'no option changed'}"


def build_reload(old: EffectiveConfig, new: EffectiveConfig) -> Reloaded:
    """Build the settings a validated candidate configuration gives.

    Args:
        old: The configuration in force.
        new: The candidate, already loaded strictly.

    Returns:
        Reloaded: The settings, and what changed.

    Raises:
        ValueError: If a combination of values is invalid (``ValidationError`` too).
    """
    config = in_force(old, new)
    try:
        sched, icmp, snmp = scheduler_settings(config), icmp_settings(config), snmp_config(config)
    except ValidationError as exc:
        raise ValueError(str(exc)) from None
    changed = project.changed_options(old.get, new.get)
    waiting = tuple(option.key for option in changed if option.reload == "restart")
    applied = tuple(option.key for option in changed if option.reload != "restart")
    return Reloaded(config, sched, icmp, snmp, RateSettings.from_config(config), applied, waiting)


async def reload_service(service: CollectorService) -> bool:
    """Apply a valid candidate configuration whole, or keep the running one (CONF-003, CFG-003).

    Args:
        service: The running service.

    Returns:
        bool: True when the candidate was applied.

    Raises:
        None
    """
    try:
        new = await asyncio.to_thread(preflight.check_config, service.parts.paths.config_dir)
        loaded = build_reload(service.parts.config, new)
        await _reload_rules(service, loaded.config)  # last: nothing after it can refuse
    except (preflight.PreflightError, ValueError) as exc:
        _LOG.error(
            "configuration reload refused, the running configuration stays: %s",
            exc,
            extra={"event_id": "collector.reload_refused"},
        )
        return False
    service.icmp_step.collector.settings = loaded.icmp
    service.snmp_step.config = service.discovery.config = loaded.snmp
    service.snmp_step.rates = loaded.rates
    service.replanner.defaults = loaded.scheduler.defaults
    service.parts.config, service.parts.scheduler = loaded.config, loaded.scheduler
    _LOG.info("%s", reload_text(loaded.applied, loaded.waiting),
              extra={"event_id": "collector.reloaded"})  # fmt: skip
    service.replanner.request()
    return True


async def _reload_rules(service: CollectorService, config: EffectiveConfig) -> None:
    """Give the inventory the rules of ``policies.toml`` and the reloaded keywords.

    Args:
        service: The running service.
        config: What the collector will run with, for the keywords.

    Returns:
        None

    Raises:
        PreflightError: If the inventory refuses them; it keeps its previous ones.
    """
    parts, config_dir = service.parts, service.parts.paths.config_dir
    audit = partial(audit_policy, parts.uow_factory, service.clock, config_dir)
    try:
        await asyncio.to_thread(reload_inventory, parts.inventory, config, config_dir, audit)
    except PolicyError as exc:
        raise preflight.files_error(exc) from None
    except Exception as exc:  # noqa: BLE001 - whatever it is, the running configuration stays
        text = f"the inventory cannot take the collection rules ({type(exc).__name__})"
        raise preflight.PreflightError("policies", text) from None
