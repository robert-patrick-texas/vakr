"""SNMP-T02, SNMP-001, SNMP-003: SNMPv3 with USM against the real snmpsim agent.

One snmpsim serves a router under a generated context name, with four
users: one per security level, and SHA-1 with DES as the older pair. The
passphrases are made up at test time. A wrong passphrase, an unknown user,
and a context the agent refuses are each a credential problem, never the
device being down (blueprint 4.3). The engine ID is found once, kept, and
found again after the agent restarts with a new one (RFC 3414, E.51).

Dependencies:
    asyncio, logging: Scenarios and the log capture.
    tests.simulators.snmp: The dataset, snmpsim runner, and resolver.

Example:
    $ uv run pytest tests/simulators/snmp/test_snmpv3_snmpsim.py
"""

import asyncio
import logging
import secrets
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.simulators.snmp.iosxe_dataset import device_records, router
from tests.simulators.snmp.simkit import StaticResolver, fake_community
from tests.simulators.snmp.snmpsim_server import V3User, snmpsim
from vakr.adapters.snmp import PysnmpSessionFactory
from vakr.collectors.snmp import SnmpPollResult, plan_from_discovery, poll_device
from vakr.collectors.snmp.poll import snmp_state
from vakr.credentials import Secret
from vakr.credentials.model import SnmpV3Credential
from vakr.credentials.vocabulary import AuthProtocol, PrivProtocol, SecurityLevel
from vakr.discovery import DiscoveryResult, discover
from vakr.domain.enums import SnmpState, SnmpVersion
from vakr.ports.clock import SystemClock
from vakr.ports.snmp import GetResult, SnmpErrorKind, SnmpSettings, SnmpTarget

UPTIME = (1, 3, 6, 1, 2, 1, 1, 3, 0)
FAST = SnmpSettings(timeout_s=1.0, retries=0)
PASS = {name: f"sim-{name}-{secrets.token_hex(6)}" for name in ("auth", "priv", "old", "wrong")}
USERS = (
    V3User("v3none"),
    V3User("v3auth", auth=("SHA256", PASS["auth"])),
    V3User("v3priv", auth=("SHA256", PASS["auth"]), priv=("AES128", PASS["priv"])),
    V3User("v3old", auth=("SHA", PASS["old"]), priv=("DES", PASS["old"])),
)


def credential(name: str, user: str, *, auth: str = "", priv: str = "") -> SnmpV3Credential:
    """Build an SNMPv3 credential for one of the simulator's users.

    Args:
        name: The credential name.
        user: The USM user name.
        auth: Override for the authentication passphrase.
        priv: Override for the privacy passphrase.

    Returns:
        SnmpV3Credential: The credential.

    Raises:
        None
    """
    if user == "v3none":
        return SnmpV3Credential(name, user, SecurityLevel.NO_AUTH_NO_PRIV)
    old = user == "v3old"
    auth_proto = AuthProtocol.SHA if old else AuthProtocol.SHA256
    auth_key = Secret(auth or PASS["old" if old else "auth"])
    if user == "v3auth":
        return SnmpV3Credential(name, user, SecurityLevel.AUTH_NO_PRIV, auth_proto, auth_key)
    priv_proto = PrivProtocol.DES if old else PrivProtocol.AES128
    priv_key = Secret(priv or PASS["old" if old else "priv"])
    level = SecurityLevel.AUTH_PRIV
    return SnmpV3Credential(name, user, level, auth_proto, auth_key, priv_proto, priv_key)


CREDENTIALS = (
    credential("none", "v3none"),
    credential("auth", "v3auth"),
    credential("priv", "v3priv"),
    credential("old", "v3old"),
    credential("bad-auth", "v3priv", auth=PASS["wrong"]),
    credential("bad-priv", "v3priv", priv=PASS["wrong"]),
    credential("stranger", "v3nobody"),
)


@pytest.fixture(scope="module")
def agent(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[int, str]]:
    """Run snmpsim with the four users for this module.

    Args:
        tmp_path_factory: Temporary directories.

    Returns:
        Iterator[tuple[int, str]]: Yields the port and the router's context name.

    Raises:
        RuntimeError: If snmpsim does not start.
    """
    context = fake_community("ctx")
    devices = {context: device_records(router(1))}
    with snmpsim(tmp_path_factory.mktemp("snmpv3"), devices, USERS) as port:
        yield port, context


def target(port: int, name: str, context: str) -> SnmpTarget:
    """Return the router as an SNMPv3 target with credential ``name``.

    Args:
        port: snmpsim's port.
        name: The credential name.
        context: The context name.

    Returns:
        SnmpTarget: The target.

    Raises:
        None
    """
    return SnmpTarget("127.0.0.1", name, port=port, version=SnmpVersion.V3, context=context)


@pytest.mark.parametrize("name", ["none", "auth", "priv", "old"])
def test_snmp_t02_each_level_discovers_and_polls(agent: tuple[int, str], name: str) -> None:
    """SNMP-T02, SNMP-001, SNMP-003: every security level and an older protocol pair work.

    Args:
        agent: The running simulator.
        name: The credential: noAuthNoPriv, authNoPriv, authPriv, SHA-1 with DES.

    Returns:
        None

    Raises:
        None
    """
    port, context = agent

    async def scenario() -> tuple[DiscoveryResult, SnmpPollResult]:
        """Discover and poll once.

        Args:
            None

        Returns:
            tuple[DiscoveryResult, SnmpPollResult]: The discovery and the poll.

        Raises:
            None
        """
        factory = PysnmpSessionFactory(StaticResolver({}, CREDENTIALS))
        async with factory.open(target(port, name, context), SnmpSettings()) as session:
            found = await discover(session, SystemClock())
            polled = await poll_device(session, plan_from_discovery(found), SystemClock())
        return found, polled

    found, polled = asyncio.run(scenario())
    assert found.complete
    assert found.system.sys_name == "rtr-sim-001.example.net"
    assert len(found.interfaces) == 13
    assert snmp_state(polled) is SnmpState.RESPONDING


@pytest.mark.parametrize(
    ("name", "words"),
    [
        ("bad-auth", "authentication failed"),
        ("bad-priv", "decryption failed"),
        ("stranger", "does not know the user"),
    ],
)
def test_snmp_t02_refusals_are_credential_problems(
    agent: tuple[int, str], name: str, words: str, caplog: pytest.LogCaptureFixture
) -> None:
    """SNMP-T02, blueprint 4.3: a wrong key or an unknown user is a credential problem.

    Args:
        agent: The running simulator.
        name: The credential.
        words: Words the message must hold.
        caplog: Log capture, checked for secrets.

    Returns:
        None

    Raises:
        None
    """
    port, context = agent

    async def scenario() -> GetResult:
        """GET sysUpTime once.

        Args:
            None

        Returns:
            GetResult: The GET result.

        Raises:
            None
        """
        factory = PysnmpSessionFactory(StaticResolver({}, CREDENTIALS))
        async with factory.open(target(port, name, context), FAST) as session:
            return await session.get([UPTIME])

    with caplog.at_level(logging.DEBUG):
        result = asyncio.run(scenario())
    error = result.error
    assert error is not None
    assert error.kind is SnmpErrorKind.CREDENTIAL
    assert error.collector_side  # never target-down (blueprint 4.3)
    assert words in error.message
    for secret in PASS.values():
        assert secret not in caplog.text
        assert secret not in repr(result)


def test_snmp_t02_unknown_context_is_not_answered_by_snmpsim(agent: tuple[int, str]) -> None:
    """SNMP-016: snmpsim drops a request for a context it does not serve; vakr times out.

    A real agent answers with an snmpUnknownContexts report, which vakr
    reads as a credential problem (the unit test of ``usm_transport``).

    Args:
        agent: The running simulator.

    Returns:
        None

    Raises:
        None
    """
    port, _ = agent

    async def scenario() -> GetResult:
        """GET sysUpTime once in a context snmpsim does not serve.

        Args:
            None

        Returns:
            GetResult: The GET result.

        Raises:
            None
        """
        factory = PysnmpSessionFactory(StaticResolver({}, CREDENTIALS))
        # No answer comes, so a short timeout tells the same.
        quick = SnmpSettings(timeout_s=0.3, retries=0)
        async with factory.open(target(port, "priv", "no-such-context"), quick) as session:
            return await session.get([UPTIME])

    result = asyncio.run(scenario())
    assert result.error is not None
    assert result.error.kind is SnmpErrorKind.TIMEOUT


def test_snmp_t02_engine_id_kept_and_found_again_after_restart(tmp_path: Path) -> None:
    """SNMP-001, RFC 3414: the engine ID is found once, kept, and found again when it changes.

    Args:
        tmp_path: snmpsim's directories.

    Returns:
        None

    Raises:
        None
    """
    context = fake_community("ctx")
    devices = {context: device_records(router(1))}
    factory = PysnmpSessionFactory(StaticResolver({}, CREDENTIALS))

    async def uptime(port: int) -> int:
        """GET sysUpTime in a fresh session; return the engine's report count.

        Args:
            port: snmpsim's port.

        Returns:
            int: Reports so far on the credential's engine (each handshake is one).

        Raises:
            None
        """
        async with factory.open(target(port, "priv", context), FAST) as session:
            result = await session.get([UPTIME])
        assert result.complete
        return factory._usm._engines["priv"].reports

    async def scenario() -> list[int]:
        """Poll twice, restart the agent with a new engine ID, and poll again.

        Args:
            None

        Returns:
            list[int]: The report count after each poll.

        Raises:
            None
        """
        counts = []
        with snmpsim(
            tmp_path / "a", devices, USERS, engine_id="80001f8880" + secrets.token_hex(8)
        ) as port:
            counts += [await uptime(port), await uptime(port)]
        with snmpsim(
            tmp_path / "b", devices, USERS, port=port, engine_id="80001f8880" + secrets.token_hex(8)
        ):
            counts.append(await uptime(port))
        return counts

    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    first, kept, again = asyncio.run(scenario())
    assert first >= 1
    assert kept == first  # found once, then kept
    assert again > kept  # found again after the change
