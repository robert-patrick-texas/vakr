"""What a credential is, without its secrets: for commands and SNMP targets (SNMP-016, E.51).

``CredentialSummary`` describes one entry of the credentials file: its name,
kind, SNMP version, security level, posture, UDP port, and context name.
``vakr credentials check`` prints it, and the code that builds an SNMP
target reads the port, the version, and the context from it, so the secrets
stay with the credential provider.

Dependencies:
    vakr.credentials.model: The credentials described.
    vakr.domain.enums: ``SnmpVersion``.

Safety:
    No field holds a secret.

Example:
    >>> from vakr.credentials.model import SnmpV2cCredential
    >>> from vakr.credentials.secret import Secret
    >>> summarize(SnmpV2cCredential("core", Secret("placeholder"), port=1161)).port
    1161
"""

from dataclasses import dataclass

from vakr.credentials.model import Credential, SnmpV3Credential
from vakr.credentials.vocabulary import SecurityLevel
from vakr.domain.enums import SnmpVersion


@dataclass(frozen=True, slots=True)
class CredentialSummary:
    """Non-secret description of one entry, for ``vakr credentials`` and SNMP targets.

    Attributes:
        name: Entry name.
        kind: ``snmp`` for a credential, ``secret`` for a ``[secrets]`` entry.
        version: SNMP version, or ``None`` for a named secret.
        security_level: SNMPv3 security level, or ``None``.
        recommended: Whether an SNMP credential meets SNMP-003; ``None`` for
            a named secret.
        port: The credential's UDP port; ``None`` for ``snmp.port``.
        context: The SNMPv3 context name; ``None`` for the default context.
    """

    name: str
    kind: str
    version: SnmpVersion | None = None
    security_level: SecurityLevel | None = None
    recommended: bool | None = None
    port: int | None = None
    context: str | None = None


def summarize(credential: Credential) -> CredentialSummary:
    """Describe an SNMP credential without its secrets.

    Args:
        credential: The credential.

    Returns:
        CredentialSummary: Its kind ``snmp``, version, security level,
        posture, port, and context.

    Raises:
        None
    """
    context = credential.context if isinstance(credential, SnmpV3Credential) else None
    return CredentialSummary(credential.name, "snmp", credential.version,
                             credential.security_level, credential.is_recommended,
                             credential.port, context)  # fmt: skip
