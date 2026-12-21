"""Test helpers shared by the SNMP simulator tests: credentials and communities.

Communities are generated with ``secrets.token_hex`` for every test run, so
nothing resembling a community is committed, and finding one in output can
only mean a leak.

Dependencies:
    secrets: Unique fake communities.
    vakr.credentials: The resolver protocol and credential types.

Example:
    >>> resolver = StaticResolver({"sim": fake_community()})
    >>> resolver.resolve(CredentialReference("sim")).name
    'sim'
"""

import secrets
from collections.abc import Mapping, Sequence
from pathlib import Path

from vakr.credentials import (
    Credential,
    CredentialNotFoundError,
    CredentialReference,
    Secret,
    SnmpV2cCredential,
)
from vakr.credentials.model import SnmpV3Credential


def fake_community(prefix: str = "simc") -> str:
    """Return a fresh, unique fake community.

    Args:
        prefix: Readable prefix; it makes leaks easy to recognise.

    Returns:
        str: For example ``simc-3f9a...``.

    Raises:
        None
    """
    return f"{prefix}-{secrets.token_hex(10)}"


class StaticResolver:
    """A ``CredentialResolver`` over in-memory v2c communities and SNMPv3 credentials.

    Attributes:
        calls: How many times ``resolve`` ran.
    """

    def __init__(
        self, communities: Mapping[str, str], extra: Sequence[SnmpV3Credential] = ()
    ) -> None:
        """Wrap each community in a credential, and add the SNMPv3 ones.

        Args:
            communities: Credential name to community.
            extra: SNMPv3 credentials, by their own names.

        Returns:
            None

        Raises:
            None
        """
        self._credentials: dict[str, Credential] = {
            name: SnmpV2cCredential(name, Secret(value)) for name, value in communities.items()
        }
        self._credentials.update({c.name: c for c in extra})
        self.calls = 0

    def __repr__(self) -> str:
        """Name the credentials only.

        Args:
            None

        Returns:
            str: The credential names.

        Raises:
            None
        """
        return f"StaticResolver({sorted(self._credentials)})"

    def resolve(self, ref: CredentialReference) -> Credential:
        """Return the credential for a reference.

        Args:
            ref: The reference.

        Returns:
            Credential: The credential.

        Raises:
            CredentialNotFoundError: If the name is unknown.
        """
        self.calls += 1
        credential = self._credentials.get(ref.name)
        if credential is None:
            raise CredentialNotFoundError(ref.name, _NOWHERE)
        return credential

    def secret(self, name: str) -> Secret:
        """Refuse named secrets, which these tests never need.

        Args:
            name: The secret name.

        Returns:
            Secret: Never returns.

        Raises:
            CredentialNotFoundError: Always.
        """
        raise CredentialNotFoundError(name, _NOWHERE)


_NOWHERE = Path("in-memory-test-credentials")
