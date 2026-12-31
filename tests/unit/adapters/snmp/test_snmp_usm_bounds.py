"""SNMP-001, E.51 #3 and #6: what one SNMPv3 engine keeps is bounded, and whom it believes.

Each engine's UDP socket closes with its last session, on one source and on
two. Every report that PySNMP matches to a request counts toward the
rebuild bound, since each may teach it an engine ID. A datagram from another
agent of the same engine never answers a request: it is dropped and counted.

Dependencies:
    asyncio, pathlib, pytest: Scenarios, the open file count, and monkeypatching.
    pyasn1, pysnmp: A fake agent that answers each request with a report.

Example:
    $ uv run pytest tests/unit/adapters/snmp/test_snmp_usm_bounds.py
"""

import asyncio
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from pyasn1.codec.ber import decoder, encoder
from pyasn1.type import univ
from pysnmp.proto import errind
from pysnmp.proto.api import v2c
from pysnmp.proto.mpmod.rfc3412 import ScopedPDU, SNMPv3Message
from pysnmp.proto.secmod.rfc3414.service import UsmSecurityParameters

from tests.simulators.snmp.simkit import StaticResolver
from vakr.adapters.snmp import PysnmpSessionFactory, usm
from vakr.adapters.snmp.pdu import Pdu, PduError, PduKind
from vakr.adapters.snmp.usm_registry import UsmEngines, open_v3
from vakr.adapters.snmp.usm_transport import UsmTransport
from vakr.credentials import Secret
from vakr.credentials.model import SnmpV3Credential
from vakr.credentials.vocabulary import AuthProtocol, PrivProtocol, SecurityLevel
from vakr.ports.snmp import SnmpErrorKind, SnmpSettings, SnmpTarget

UPTIME = Pdu(PduKind.GET, ((1, 3, 6, 1, 2, 1, 1, 3, 0),))
UNKNOWN_USER = "1.3.6.1.6.3.15.1.1.3.0"  # usmStatsUnknownUserNames
AUTH, PRIVACY = Secret("placeholder-a1"), Secret("placeholder-p1")
PRIV = SnmpV3Credential(
    "v3", "user", SecurityLevel.AUTH_PRIV, AuthProtocol.SHA256, AUTH, PrivProtocol.AES128, PRIVACY
)


def _open_files() -> int:
    """Count this process's open file descriptors.

    Args:
        None

    Returns:
        int: The count.

    Raises:
        None
    """
    return sum(1 for _ in Path("/proc/self/fd").iterdir())


def _report(data: bytes) -> bytes:
    """Answer an SNMPv3 request with a report from a new, random engine ID.

    Args:
        data: The request.

    Returns:
        bytes: A noAuthNoPriv report of an unknown user, with the request's message ID.

    Raises:
        None
    """
    request, _ = decoder.decode(data, asn1Spec=SNMPv3Message())
    engine_id = bytes.fromhex("80001f8804") + secrets.token_bytes(12)
    reply = SNMPv3Message()
    reply.setComponentByPosition(0, 3)
    header = reply.setComponentByPosition(1).getComponentByPosition(1)
    for n, value in enumerate((int(request[1][0]), 65507, b"\x00", 3)):
        header.setComponentByPosition(n, value)
    usm_params = UsmSecurityParameters()
    for n, value in enumerate((engine_id, 1, 1, b"", b"", b"")):
        usm_params.setComponentByPosition(n, value)
    reply.setComponentByPosition(2, encoder.encode(usm_params))
    report = v2c.ReportPDU()
    v2c.apiPDU.set_defaults(report)
    v2c.apiPDU.set_request_id(report, 0)
    v2c.apiPDU.set_varbinds(report, [(univ.ObjectIdentifier(UNKNOWN_USER), v2c.Counter32(1))])
    scoped = ScopedPDU()
    scoped.setComponentByPosition(0, engine_id)
    scoped.setComponentByPosition(1, b"")
    scoped.setComponentByPosition(2)
    scoped.getComponentByPosition(2).setComponentByType(
        report.tagSet, report, verifyConstraints=False, matchTags=False, matchConstraints=False
    )
    reply.setComponentByPosition(3).getComponentByPosition(3).setComponentByPosition(0, scoped)
    return encoder.encode(reply)


class ReportingAgent(asyncio.DatagramProtocol):
    """A broken or hostile agent: each request gets a report from a new engine ID."""

    def connection_made(self, transport: Any) -> None:
        """Keep the socket.

        Args:
            transport: The agent's datagram transport.

        Returns:
            None

        Raises:
            None
        """
        self.transport = transport

    def datagram_received(self, data: bytes, addr: Any) -> None:
        """Answer with a report.

        Args:
            data: The request.
            addr: The sender.

        Returns:
            None

        Raises:
            None
        """
        self.transport.sendto(_report(data), addr)


def test_snmp_001_an_engine_socket_closes_with_its_last_session() -> None:
    """E.51 #3: each source's socket closes with its last session, alone or beside another.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    credential = SnmpV3Credential("lab-v3", "labuser", SecurityLevel.NO_AUTH_NO_PRIV)
    peer = ("192.0.2.1", 161)
    held = SnmpTarget(peer[0], "lab-v3")
    cycled = SnmpTarget(peer[0], "lab-v3", source_address="127.0.0.1")

    async def cycle(engines: UsmEngines, target: SnmpTarget, times: int) -> None:
        """Open and close sessions; none sends anything.

        Args:
            engines: The registry.
            target: The agent, with its source.
            times: How many sessions.

        Returns:
            None

        Raises:
            None
        """
        for _ in range(times):
            async with open_v3(engines, credential, peer, target):
                await asyncio.sleep(0.01)
            await asyncio.sleep(0.01)

    async def scenario() -> list[int]:
        """Count open files around each run of sessions.

        Args:
            None

        Returns:
            list[int]: The counts before and after one source, then two.

        Raises:
            None
        """
        engines = UsmEngines()
        await cycle(engines, held, 1)  # builds the engine
        counts = [_open_files()]
        await cycle(engines, held, 5)
        counts.append(_open_files())
        async with open_v3(engines, credential, peer, held):
            await asyncio.sleep(0.01)
            counts.append(_open_files())
            await cycle(engines, cycled, 5)
            counts.append(_open_files())
        return counts

    before, after, holding, beside = asyncio.run(scenario())
    assert after == before
    assert beside == holding


def test_snmp_001_every_report_counts_toward_the_rebuild(monkeypatch: pytest.MonkeyPatch) -> None:
    """E.51 #3: an agent that sends a new engine ID in each report wears the engine out.

    Args:
        monkeypatch: Lowers the bound.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setattr(usm, "MAX_PEERS", 2)

    async def scenario() -> tuple[list[SnmpErrorKind], int, bool, bool]:
        """Poll the reporting agent three times, then ask for the engine again.

        Args:
            None

        Returns:
            tuple[list[SnmpErrorKind], int, bool, bool]: Each poll's error
            kind, the reports counted, whether the engine was worn, and
            whether it was rebuilt.

        Raises:
            None
        """
        loop = asyncio.get_running_loop()
        agent, _ = await loop.create_datagram_endpoint(ReportingAgent, local_addr=("127.0.0.1", 0))
        port = agent.get_extra_info("sockname")[1]
        engines, kinds = UsmEngines(), []
        try:
            for _ in range(3):
                target = SnmpTarget("127.0.0.1", "v3", port)
                async with open_v3(engines, PRIV, ("127.0.0.1", port), target) as transport:
                    with pytest.raises(PduError) as caught:
                        await transport.send(UPTIME, 1.0)
                    kinds.append(caught.value.error.kind)
        finally:
            agent.close()
        worn = engines._engines["v3"]
        again = await engines.acquire(PRIV)
        engines.release(again)
        return kinds, worn.reports, worn.worn, again is not worn

    kinds, reports, worn, rebuilt = asyncio.run(scenario())
    assert kinds == [SnmpErrorKind.CREDENTIAL] * 3  # never the device being down
    assert (reports, worn, rebuilt) == (3, True, True)


class _Messages:
    """PySNMP's message dispatcher, reduced to the callback of the last request."""

    def __init__(self) -> None:
        """Start with no request.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        self.callback: Any = None

    def send_pdu(self, *args: Any) -> None:
        """Keep the request's callback.

        Args:
            *args: PySNMP's arguments; [13] is the callback.

        Returns:
            None

        Raises:
            None
        """
        self.callback = args[13]

    def receive_message(self, *_args: Any) -> None:
        """Match any datagram to the last request, by message ID as PySNMP does.

        Args:
            *_args: The engine, domain, sender, and datagram.

        Returns:
            None

        Raises:
            None
        """
        status = {"errorIndication": errind.wrongDigest}
        self.callback(None, None, None, None, None, None, None, None, None, status, None, None)


def test_snmp_001_a_reply_from_another_agent_answers_nothing() -> None:
    """E.51 #6: PySNMP matches by message ID, so the session checks the sender itself.

    Two agents share the credential's engine. A report that the other agent
    sends to this request is dropped and counted; this agent's own is taken.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    dispatcher = SimpleNamespace(get_timer_resolution=lambda: 0.1)
    size = SimpleNamespace(syntax=usm.MAX_MESSAGE)
    mib = SimpleNamespace(import_symbols=lambda *_: (size,))
    engine = SimpleNamespace(message_dispatcher=_Messages(), transport_dispatcher=dispatcher,
                             get_mib_builder=lambda: mib)  # fmt: skip
    shared = usm.UsmEngine(engine, PRIV, b"")  # ty: ignore[invalid-argument-type]
    polled, other = ("192.0.2.1", 161), ("192.0.2.2", 161)
    shared._open.update({polled: 1, other: 1})
    transport = UsmTransport(shared, (1,), polled, "", "192.0.2.1:161")

    async def scenario() -> tuple[bool, PduError]:
        """Send, let the other agent answer, then this one.

        Args:
            None

        Returns:
            tuple[bool, PduError]: Whether the other agent's report ended
            the attempt, and the error this agent's report gave.

        Raises:
            None
        """
        sent = asyncio.create_task(transport.send(UPTIME, 1.0))
        await asyncio.sleep(0)
        shared._receive(None, (1,), other, b"")
        await asyncio.sleep(0)
        ended = sent.done()
        shared._receive(None, (1,), polled, b"")
        with pytest.raises(PduError) as caught:
            await sent
        return ended, caught.value

    ended, error = asyncio.run(scenario())
    assert not ended
    assert error.error.kind is SnmpErrorKind.CREDENTIAL
    assert (shared.unexpected, shared.reports, shared.sender) == (1, 2, None)


def test_snmp_017_a_request_states_the_largest_answer_that_fits() -> None:
    """SNMP-017, E.74: ``msgMaxSize`` on the wire is the path's limit, for each agent its own.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    got: list[bytes] = []

    class Silent(asyncio.DatagramProtocol):
        """Keeps what it receives and never answers."""

        def datagram_received(self, data: bytes, addr: Any) -> None:  # noqa: ARG002
            """Keep one datagram.

            Args:
                data: The datagram.
                addr: The sender.

            Returns:
                None

            Raises:
                None
            """
            got.append(data)

    async def scenario() -> None:
        """Send one request with each limit, on one engine.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        loop = asyncio.get_running_loop()
        agent, _ = await loop.create_datagram_endpoint(Silent, local_addr=("127.0.0.1", 0))
        peer = ("127.0.0.1", agent.get_extra_info("sockname")[1])
        target, engines = SnmpTarget("127.0.0.1", "a", port=peer[1]), UsmEngines()
        ask = Pdu(PduKind.GET, ((1, 3, 6, 1, 2, 1, 1, 3, 0),))
        for limit in (1372, 1352):
            async with open_v3(engines, PRIV, peer, target, limit) as transport:
                assert await transport.send(ask, 0.1) is None
        agent.close()

    asyncio.run(scenario())
    heads = [decoder.decode(data, asn1Spec=SNMPv3Message())[0][1] for data in got]
    assert [int(head["msgMaxSize"]) for head in heads] == [1372, 1352]


@pytest.mark.parametrize(("address", "limit"), [("192.0.2.1", 1252), ("2001:db8::1", 1232)])
def test_snmp_017_the_setting_reaches_the_snmpv3_message_and_the_request_size(
    address: str, limit: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SNMP-017, E.74: a session of the factory takes both limits from ``mtu`` and the family.

    Args:
        address: The agent's address.
        limit: The largest message expected at an MTU of 1280.
        monkeypatch: Replaces the SNMPv3 transport.

    Returns:
        None

    Raises:
        None
    """
    stated: list[int] = []

    @asynccontextmanager
    async def no_socket(*args: Any) -> Any:
        """Keep the limit; open nothing.

        Args:
            *args: What the factory gives ``open_v3``; the limit is last.

        Returns:
            Any: Yields a transport that only forgets.

        Raises:
            None
        """
        stated.append(args[-1])
        yield SimpleNamespace(forget=lambda: None)

    async def scenario() -> int:
        """Open one session.

        Args:
            None

        Returns:
            int: The limit of its request engine.

        Raises:
            None
        """
        target = SnmpTarget(address, PRIV.name)
        async with factory.open(target, SnmpSettings(mtu=1280)) as session:
            return session._engine.limit  # ty: ignore[missing-attribute]

    monkeypatch.setattr("vakr.adapters.snmp.factory.open_v3", no_socket)
    factory = PysnmpSessionFactory(StaticResolver({}, [PRIV]))
    assert asyncio.run(scenario()) == limit
    assert stated == [limit]
