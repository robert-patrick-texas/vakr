"""Read the target guardrails from configuration (15.5, SEC-015, E.26, E.51).

The rule lives in ``vakr.domain.targets``; this module reads its three
settings once, so the inventory checks and the collector's ICMP and SNMP
steps build the same policy from the same keys.

Dependencies:
    vakr.config.loader: The effective configuration.
    vakr.domain.targets: The policy and its keys.

Safety:
    Reads configuration only. Messages name the key and the entry.

Example:
    >>> from vakr.config.loader import EffectiveConfig
    >>> target_policy(EffectiveConfig({})).allow_loopback
    False
"""

from vakr.config.loader import EffectiveConfig
from vakr.domain.targets import ALLOWED_KEY, DEFAULT_DENIED, DENIED_KEY, LOOPBACK_KEY, TargetPolicy


def target_policy(config: EffectiveConfig) -> TargetPolicy:
    """Build the target guardrails from configuration.

    Args:
        config: The effective configuration.

    Returns:
        TargetPolicy: Allow and deny networks, and whether loopback may be polled.

    Raises:
        ValueError: If an entry is not an address or CIDR.
    """
    allowed = config.get(ALLOWED_KEY) or []
    denied = config.get(DENIED_KEY, list(DEFAULT_DENIED))
    loopback = bool(config.get(LOOPBACK_KEY, False))
    return TargetPolicy.parse(list(allowed), list(denied or []), loopback)
