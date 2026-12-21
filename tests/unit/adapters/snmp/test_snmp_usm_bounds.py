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

from vakr.adapters.snmp import usm
from vakr.adapters.snmp.pdu import Pdu, PduError, PduKind
from vakr.adapters.snmp.usm_registry import UsmEngines, open_v3
from vakr.adapters.snmp.usm_transport import UsmTransport
from vakr.credentials import Secret
from vakr.credentials.model import SnmpV3Credential
from vakr.credentials.vocabulary import AuthProtocol, PrivProtocol, SecurityLevel
from vakr.ports.snmp import SnmpErrorKind, SnmpTarget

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
    engine = SimpleNamespace(message_dispatcher=_Messages(), transport_dispatcher=dispatcher)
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
