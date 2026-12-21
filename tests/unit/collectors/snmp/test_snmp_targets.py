"""SNMP-T11: the one rule that builds every SNMP target (SNMP-016, E.51).

The port comes from the credential, else ``snmp.port``; the version and
the context from the credential; the source address from this collector's
key for the target's address family. ``vakr snmp --port`` and ``--source``
win for one command. The collector reads the credential in a worker thread.

Dependencies:
    pytest; vakr.collectors.snmp.config, vakr.app.collector.snmp_parts.

Example:
    $ uv run pytest tests/unit/collectors/snmp/test_snmp_targets.py
"""

import asyncio
import threading
from datetime import timedelta
from pathlib import Path

import pytest

from tests.unit.app.collector.col_fakes import make_device
from vakr.app.collector.snmp_parts import snmp_target
from vakr.collectors.snmp.config import SnmpConfig, snmp_config
from vakr.config.loader import EffectiveConfig
from vakr.credentials import CredentialNotFoundError, CredentialReference, CredentialSummary
from vakr.credentials.vocabulary import SecurityLevel
from vakr.domain.enums import AddressFamily, SnmpVersion
from vakr.ports.snmp import SnmpErrorKind, SnmpSessionError, SnmpSettings

V4, V6 = AddressFamily.IPV4, AddressFamily.IPV6
SOURCES = {V4: "198.51.100.7", V6: "2001:db8::7"}
V3 = CredentialSummary("core", "snmp", SnmpVersion.V3, SecurityLevel.AUTH_PRIV, True, 10161,
                       "vlan-10")  # fmt: skip
V2C = CredentialSummary("edge", "snmp", SnmpVersion.V2C, None, False)


def _config(sources: dict[AddressFamily, str] | None = None) -> SnmpConfig:
    """Return ``[snmp]`` settings with the given source addresses.

    Args:
        sources: This collector's source address for each family.

    Returns:
        SnmpConfig: The default port 161 and the sources.

    Raises:
        None
    """
    return SnmpConfig(161, SnmpSettings(), timedelta(days=1), timedelta(days=7), sources or {})


def _lookup(ref: CredentialReference) -> CredentialSummary:
    """Describe the two test credentials.

    Args:
        ref: The credential.

    Returns:
        CredentialSummary: Its description.

    Raises:
        CredentialNotFoundError: For any other name.
    """
    found = {"core": V3, "edge": V2C}.get(ref.name)
    if found is None:
        raise CredentialNotFoundError(ref.name, Path("in-memory"))
    return found


def test_snmp_t11_port_version_and_context_come_from_the_credential() -> None:
    """SNMP-T11: the credential's port, version and context; else snmp.port and SNMPv2c.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    config = _config()
    v3 = config.target("192.0.2.1", "core", lookup=_lookup)
    assert (v3.port, v3.version, v3.context) == (10161, SnmpVersion.V3, "vlan-10")
    v2c = config.target("192.0.2.1", "edge", lookup=_lookup)
    assert (v2c.port, v2c.version, v2c.context) == (161, SnmpVersion.V2C, None)
    assert config.target("192.0.2.1", "core", lookup=_lookup, port=1161).port == 1161
    # A credential nobody can describe: the adapter names the problem at session open.
    unknown = config.target("192.0.2.1", "absent", lookup=_lookup)
    assert (unknown.port, unknown.version, unknown.context) == (161, SnmpVersion.V2C, None)
    assert config.target("192.0.2.1", "core").version is SnmpVersion.V2C


@pytest.mark.parametrize(
    ("address", "family", "sources", "source", "resolves_in"),
    [
        ("192.0.2.1", None, SOURCES, "198.51.100.7", None),
        ("2001:db8::1", None, SOURCES, "2001:db8::7", None),
        ("192.0.2.1", None, {V6: "2001:db8::7"}, None, None),
        ("192.0.2.1", None, None, None, None),
        ("core-1.example.net", V6, SOURCES, "2001:db8::7", V6),
        ("core-1.example.net", None, SOURCES, "198.51.100.7", V4),
        ("core-1.example.net", None, {V6: "2001:db8::7"}, "2001:db8::7", V6),
        ("core-1.example.net", None, None, None, None),
    ],
)
def test_snmp_t11_the_source_follows_the_address_family(
    address: str, family: AddressFamily | None, sources: dict[AddressFamily, str] | None,
    source: str | None, resolves_in: AddressFamily | None,
) -> None:  # fmt: skip
    """SNMP-T11, E.51: an IPv4 target sends from the IPv4 source, an IPv6 one from the IPv6.

    A DNS name with no family resolves in the family of the source it takes.

    Args:
        address: The agent.
        family: The device's preferred family.
        sources: This collector's sources.
        source: The source the target must take.
        resolves_in: The family the target must name.

    Returns:
        None

    Raises:
        None
    """
    target = _config(sources).target(address, "edge", family, lookup=_lookup)
    assert (target.source_address, target.family) == (source, resolves_in)


def test_snmp_t11_vakr_snmp_source_wins() -> None:
    """SNMP-T11: ``vakr snmp --source`` wins over the collector's key for one command.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    target = _config(SOURCES).target("192.0.2.1", "edge", source="192.0.2.200")
    assert target.source_address == "192.0.2.200"


def test_snmp_t11_snmp_config_reads_each_collectors_own_keys() -> None:
    """SNMP-016, MPOS-001: each position reads its own source keys; empty lets the kernel choose.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    east = snmp_config(EffectiveConfig({"snmp": {"source_ipv4": "198.51.100.7"}}))
    west = snmp_config(EffectiveConfig({"snmp": {"source_ipv4": "", "source_ipv6": "2001:db8::9"}}))
    assert (east.sources, west.sources) == ({V4: "198.51.100.7"}, {V6: "2001:db8::9"})
    assert snmp_config(EffectiveConfig({})).sources == {}


def test_snmp_t11_the_collector_reads_the_credential_off_the_event_loop() -> None:
    """SNMP-T11, 15.2: polling and discovery read the credential in a worker thread.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    threads: list[threading.Thread] = []

    def lookup(ref: CredentialReference) -> CredentialSummary:
        """Describe a credential, and note the thread that asked.

        Args:
            ref: The credential.

        Returns:
            CredentialSummary: Its description.

        Raises:
            CredentialNotFoundError: For an unknown name.
        """
        threads.append(threading.current_thread())
        return _lookup(ref)

    target = asyncio.run(
        snmp_target(make_device(10, credential_ref="core"), _config(SOURCES), lookup)
    )
    assert (target.port, target.context, target.source_address) == (10161, "vlan-10",
                                                                    "198.51.100.7")  # fmt: skip
    assert threads
    assert threads[0] is not threading.main_thread()
    with pytest.raises(SnmpSessionError) as missing:
        asyncio.run(snmp_target(make_device(10, credential_ref=None), _config(), lookup))
    assert missing.value.error.kind is SnmpErrorKind.CREDENTIAL
    with pytest.raises(SnmpSessionError) as wrong:  # the IPv4 broadcast is never one agent
        asyncio.run(snmp_target(make_device(255, poll_address="255.255.255.255"), _config(), None))
    assert wrong.value.error.kind is SnmpErrorKind.TRANSPORT
