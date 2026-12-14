"""What the configuration and the person who ran a command say of a plan (E.43).

Dependencies:
    vakr.inventory.guardrails: The networks that vakr may poll (15.5).

Safety:
    Holds the name of a credential, never the secret (SEC-001).

Example:
    >>> Terms().audience, Terms().fresh
    ('vakr', frozenset())
"""

from dataclasses import dataclass, field

from vakr.inventory.guardrails import TargetPolicy


@dataclass(frozen=True, slots=True)
class Terms:
    """What a plan needs beside the bundle and the store.

    Attributes:
        audience: The short name that vakr has in hirdir.
        credential: The SNMP credential of a new device, if one is set.
        targets: The networks that vakr may poll (15.5).
        fresh: The keys in hirdir of the records that a person called new, so that none of
            vakr's is compared with them (E.43 #10).
    """

    audience: str = "vakr"
    credential: str | None = None
    targets: TargetPolicy = field(default_factory=TargetPolicy)
    fresh: frozenset[str] = frozenset()
