"""Read the ``[snmp]`` configuration, and build every SNMP target from it (SNMP-016).

The option catalog (``vakr.defaults/options.toml``) declares and validates
every ``snmp.*`` key with its Appendix E default; this module turns the
validated values into the types the collector uses. A key missing from a
hand-built configuration falls back to the same default.

``SnmpConfig.target`` is the one rule for an agent's target, for polling,
discovery, rediscovery, and ``vakr snmp`` (E.51): the port, the version, and
the context come from the credential, and the source address from this
collector's key for the target's address family.

Dependencies:
    vakr.config.loader: ``EffectiveConfig``.
    vakr.config.targets: The target guardrails each session applies (SEC-015).
    vakr.lifecycle.configmerge: Duration parsing.
    vakr.ports.snmp: ``SnmpSettings`` and ``SnmpTarget``.
    vakr.credentials: The credential's description, without its secrets.

Safety:
    No key here holds a secret; communities live in the credentials file.
    A target names its credential; its secrets stay with the provider.

Example:
    >>> from vakr.config.loader import EffectiveConfig
    >>> cfg = snmp_config(EffectiveConfig({"snmp": {"timeout": "3s"}}))
    >>> cfg.settings.timeout_s, cfg.port, cfg.rediscovery_interval.days
    (3.0, 161, 1)
"""

import ipaddress
from collections.abc import Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import timedelta

from vakr.config.loader import EffectiveConfig
from vakr.config.targets import target_policy
from vakr.credentials import CredentialError, CredentialReference, CredentialSummary
from vakr.domain.enums import AddressFamily, SnmpVersion
from vakr.lifecycle.configmerge import parse_duration
from vakr.ports.snmp import SnmpSettings, SnmpTarget
from vakr.ports.snmp.settings import (
    DEFAULT_MAX_REPETITIONS,
    DEFAULT_MAX_VARBINDS,
    DEFAULT_MAX_WALK_ROWS,
    DEFAULT_MTU,
    DEFAULT_RETRIES,
)
from vakr.ports.snmp.target import DEFAULT_PORT

DEFAULT_REDISCOVERY = "24h"  # E.9, DISC-002
DEFAULT_REPROBE = "7d"  # E.9, DISC-009
SOURCE_KEYS = {AddressFamily.IPV4: "snmp.source_ipv4", AddressFamily.IPV6: "snmp.source_ipv6"}
"""This collector's source address for each family (E.51); empty lets the kernel choose."""

type SummaryLookup = Callable[[CredentialReference], CredentialSummary]
"""Describes a credential without its secrets, such as ``FileCredentialProvider.summary``."""


@dataclass(frozen=True, slots=True)
class SnmpConfig:
    """The effective ``[snmp]`` settings.

    Attributes:
        port: UDP port of SNMP agents.
        settings: The per-session request budget.
        rediscovery_interval: How often each device is rediscovered.
        capability_reprobe_interval: How long learned counter limitations
            are trusted before they are probed again.
        sources: This collector's source address for each family; a family
            without one lets the kernel choose.
    """

    port: int
    settings: SnmpSettings
    rediscovery_interval: timedelta
    capability_reprobe_interval: timedelta
    sources: Mapping[AddressFamily, str] = field(default_factory=dict)

    def target(
        self, address: str, credential: str, family: AddressFamily | None = None, *,
        lookup: SummaryLookup | None = None, port: int | None = None, source: str | None = None,
    ) -> SnmpTarget:  # fmt: skip
        """Build the target of one agent: the one rule for every SNMP session (E.51).

        Args:
            address: The agent's IP literal or DNS name.
            credential: The credential's name.
            family: The preferred family of a DNS name.
            lookup: Describes the credential; a credential it can't describe
                gets ``snmp.port`` and SNMPv2c, and the adapter names the problem.
            port: ``vakr snmp --port``, which wins over the credential's.
            source: ``vakr snmp --source``, which wins over this collector's.

        Returns:
            SnmpTarget: The port: ``port``, else the credential's, else
            ``snmp.port``. The credential's version and context. The source
            for the target's family; a DNS name without a family resolves in
            the family of its source.

        Raises:
            ValidationError: If a field can't make a target.
        """
        about = _describe(lookup, credential)
        literal = _family_of(address)
        if source is None:
            wanted = literal or family
            first = self.sources.get(AddressFamily.IPV4) or self.sources.get(AddressFamily.IPV6)
            source = self.sources.get(wanted) if wanted else first
        if family is None and literal is None and source is not None:
            family = _family_of(source)
        if port is None:  # --port 0 must reach SnmpTarget's check
            port = about.port or self.port
        return SnmpTarget(address, credential, port, family, about.version or SnmpVersion.V2C,
                          source, about.context)  # fmt: skip


def snmp_config(config: EffectiveConfig, *, guarded: bool = True) -> SnmpConfig:
    """Build the SNMP settings from the effective configuration.

    Args:
        config: The validated effective configuration.
        guarded: Read the target guardrails (SEC-015); ``vakr snmp``, run by
            hand at an address a person names, passes False (E.51).

    Returns:
        SnmpConfig: Settings and intervals.

    Raises:
        ValueError: If a value is malformed, which validation normally
            prevents, a target guardrail entry included.
    """
    settings = SnmpSettings(
        timeout_s=parse_duration(config.get("snmp.timeout", "2s")),
        retries=int(config.get("snmp.retries", DEFAULT_RETRIES)),
        max_varbinds=int(config.get("snmp.max_varbinds", DEFAULT_MAX_VARBINDS)),
        max_repetitions=int(config.get("snmp.max_repetitions", DEFAULT_MAX_REPETITIONS)),
        max_walk_rows=int(config.get("snmp.max_walk_rows", DEFAULT_MAX_WALK_ROWS)),
        targets=target_policy(config) if guarded else None,
        mtu=int(config.get("snmp.mtu", DEFAULT_MTU)),
    )
    rediscovery = parse_duration(config.get("snmp.rediscovery_interval", DEFAULT_REDISCOVERY))
    reprobe = parse_duration(config.get("snmp.capability_reprobe_interval", DEFAULT_REPROBE))
    return SnmpConfig(
        port=int(config.get("snmp.port", DEFAULT_PORT)),
        settings=settings,
        rediscovery_interval=timedelta(seconds=rediscovery),
        capability_reprobe_interval=timedelta(seconds=reprobe),
        sources={f: str(v) for f, key in SOURCE_KEYS.items() if (v := config.get(key))},
    )


def _describe(lookup: SummaryLookup | None, name: str) -> CredentialSummary:
    """Describe a credential, or give a blank description when it can't be described.

    Args:
        lookup: Describes credentials; ``None`` for none.
        name: The credential's name.

    Returns:
        CredentialSummary: The description, or one with no version, port, or
        context. The adapter resolves the credential at session open and names
        any problem then, so the message stays in one place.

    Raises:
        None
    """
    if lookup is not None:
        with suppress(CredentialError):  # the adapter names it at session open
            return lookup(CredentialReference(name))
    return CredentialSummary(name, "snmp")


def _family_of(text: str) -> AddressFamily | None:
    """Return the family of an IP literal.

    Args:
        text: An IP literal or a DNS name.

    Returns:
        AddressFamily | None: ``None`` for a DNS name.

    Raises:
        None
    """
    try:
        return AddressFamily.IPV4 if ipaddress.ip_address(text).version == 4 else AddressFamily.IPV6
    except ValueError:
        return None
