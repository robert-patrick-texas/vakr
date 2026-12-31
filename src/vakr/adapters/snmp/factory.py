"""Open PySNMP sessions, SNMPv2c or SNMPv3: credential, address, socket, and lock (15.2).

``PysnmpSessionFactory.open`` does, in order and only for the session's
lifetime:

1. turns off library packet debugging, which would print secrets;
2. resolves a DNS name with a bounded lookup, observed as a resolution
   failure rather than as the device being down (9.11);
3. checks the optional source address can be bound, so a bad one is a
   collector problem instead of an endless timeout;
4. resolves the credential *by name* in a worker thread, because the file
   provider does blocking I/O (SNMP-015);
5. opens the transport for the credential's version: an SNMPv2c dispatcher
   of its own, or the SNMPv3 credential's kept USM engine (E.51);
6. creates the engine and session, sharing the device's lock with every
   other open session to it (SNMP-012).

Leaving the context closes the socket and drops the credential, even when
the poll was cancelled or timed out.

Dependencies:
    asyncio, ipaddress, socket: Lookups and the source-address check.
    vakr.credentials: The resolver and credential types.
    vakr.adapters.snmp: Transports, engine, session, and USM engines.

Safety:
    Every failure becomes ``SnmpSessionError`` with an operator message that
    names the credential, never its value.

Example:
    >>> PysnmpSessionFactory(resolver=None)
    PysnmpSessionFactory(open_sessions=0)
"""

import asyncio
import ipaddress
import socket
from collections.abc import AsyncGenerator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import replace

from vakr.adapters.snmp import messages
from vakr.adapters.snmp.engine import RequestEngine
from vakr.adapters.snmp.guards import RedactedCommunity, quiet_library_debug
from vakr.adapters.snmp.session import DeviceLocks, PeerKey, PysnmpSession, Transport
from vakr.adapters.snmp.sizing import message_limit
from vakr.adapters.snmp.transport import open_v2c
from vakr.adapters.snmp.usm_registry import UsmEngines, open_v3
from vakr.credentials import CredentialError, CredentialReference, CredentialResolver
from vakr.credentials.model import Credential, SnmpV3Credential
from vakr.domain.enums import AddressFamily, SnmpVersion
from vakr.domain.errors import ValidationError
from vakr.domain.targets import target_problem
from vakr.ports.clock import Clock, SystemClock
from vakr.ports.snmp import SnmpErrorKind, SnmpSession, SnmpSessionError, SnmpSettings, SnmpTarget

RESOLVE_TIMEOUT_S = 5.0  # E.23: bound on one DNS lookup for an SNMP target
_FAMILIES = {AddressFamily.IPV4: socket.AF_INET, AddressFamily.IPV6: socket.AF_INET6}


class PysnmpSessionFactory:
    """Opens SNMPv2c and SNMPv3 sessions with PySNMP (``SnmpSessionFactory``)."""

    def __init__(
        self,
        resolver: CredentialResolver | None,
        clock: Clock | None = None,
        resolve_timeout_s: float = RESOLVE_TIMEOUT_S,
    ) -> None:
        """Create a factory.

        Args:
            resolver: Resolves credential names; called once per session.
            clock: Monotonic time for effort accounting; the system clock
                when ``None``.
            resolve_timeout_s: Bound on a DNS lookup.

        Returns:
            None

        Raises:
            None
        """
        self._resolver = resolver
        self._clock = SystemClock() if clock is None else clock
        self._resolve_timeout_s = resolve_timeout_s
        self._locks = DeviceLocks()
        self._usm = UsmEngines()

    def __repr__(self) -> str:
        """Describe the factory without its resolver.

        Args:
            None

        Returns:
            str: The number of agents with open sessions.

        Raises:
            None
        """
        return f"PysnmpSessionFactory(open_sessions={len(self._locks)})"

    def open(
        self, target: SnmpTarget, settings: SnmpSettings
    ) -> AbstractAsyncContextManager[SnmpSession]:
        """Return a context manager that opens a session and always closes it.

        Args:
            target: The agent.
            settings: The request budget.

        Returns:
            AbstractAsyncContextManager[SnmpSession]: The session context.

        Raises:
            SnmpSessionError: On entry, if the session cannot be opened.
        """
        return self._session(target, settings)

    @asynccontextmanager
    async def _session(
        self, target: SnmpTarget, settings: SnmpSettings
    ) -> AsyncGenerator[SnmpSession]:
        """Open, yield, and close one session.

        Args:
            target: The agent.
            settings: The request budget.

        Returns:
            AsyncGenerator[SnmpSession]: Yields the open session once.

        Raises:
            SnmpSessionError: If the session cannot be opened.
        """
        quiet_library_debug()
        peer = await self._resolve(target)
        if settings.targets is not None and (why := target_problem(peer[0], settings.targets)):
            what = f"the address {why}"  # SEC-015: a resolved name's address too
            raise SnmpSessionError(messages.collector(SnmpErrorKind.REFUSED, target.label, what))
        _check_source(target)
        credential = await self._credential(target)
        if target.version is not credential.version:  # the credential decides (E.51)
            context = target.context if credential.version is SnmpVersion.V3 else None
            target = replace(target, version=credential.version, context=context)
        opened = self._transport(credential, peer, target, settings)
        lock = self._locks.acquire(peer)
        try:
            async with opened as transport:
                engine = RequestEngine(transport, settings, lock, self._clock, target.label,
                                       peer[0])  # fmt: skip
                session = PysnmpSession(target, engine, transport)
                try:
                    yield session
                finally:
                    session.close()
        finally:
            self._locks.release(peer)

    def _transport(
        self, credential: Credential, peer: PeerKey, target: SnmpTarget, settings: SnmpSettings
    ) -> AbstractAsyncContextManager[Transport]:
        """Choose the transport for the credential's SNMP version.

        Args:
            credential: The resolved credential.
            peer: The agent's resolved address and port.
            target: The agent.
            settings: The request budget.

        Returns:
            AbstractAsyncContextManager[Transport]: Opens and closes the transport.

        Raises:
            None
        """
        if isinstance(credential, SnmpV3Credential):
            return open_v3(self._usm, credential, peer, target,
                           message_limit(settings.mtu, peer[0]))  # fmt: skip
        auth = RedactedCommunity(credential.community.reveal(), mpModel=1)
        return open_v2c(auth, peer, target, settings)

    async def _resolve(self, target: SnmpTarget) -> PeerKey:
        """Resolve the target to one IP address, with a bounded DNS lookup (9.11).

        Args:
            target: The agent.

        Returns:
            PeerKey: The IP address and port to send to.

        Raises:
            SnmpSessionError: ``RESOLUTION`` if the lookup fails, times out,
                or yields an address that cannot be an agent.
        """
        try:
            return (str(ipaddress.ip_address(target.address)), target.port)
        except ValueError:
            pass  # a DNS name
        family = socket.AF_UNSPEC if target.family is None else _FAMILIES[target.family]
        what: str | None = None
        try:
            async with asyncio.timeout(self._resolve_timeout_s):
                infos = await asyncio.get_running_loop().getaddrinfo(
                    target.address, target.port, family=family, type=socket.SOCK_DGRAM
                )
            address = str(infos[0][4][0])
            SnmpTarget(address, target.credential, target.port)  # same guardrails as literals
        except TimeoutError:
            what = f"DNS lookup of {target.address} took longer than {self._resolve_timeout_s:g} s"
        except OSError, IndexError:
            what = f"{target.address} did not resolve to an address"
        except ValidationError:
            what = f"{target.address} resolved to an address that cannot be an SNMP agent"
        if what is not None:
            raise SnmpSessionError(messages.collector(SnmpErrorKind.RESOLUTION, target.label, what))
        return (address, target.port)

    async def _credential(self, target: SnmpTarget) -> Credential:
        """Resolve the credential by name, off the event loop (15.2, SNMP-015).

        Args:
            target: The agent, naming its credential.

        Returns:
            Credential: The SNMPv2c or SNMPv3 credential.

        Raises:
            SnmpSessionError: ``CREDENTIAL`` if it cannot be resolved.
        """
        what: str | None = None
        credential: Credential | None = None
        resolver = self._resolver
        if resolver is None:
            what = "no credential provider is configured"
            raise SnmpSessionError(messages.collector(SnmpErrorKind.CREDENTIAL, target.label, what))
        try:
            ref = CredentialReference(target.credential)
            credential = await asyncio.to_thread(resolver.resolve, ref)
        except CredentialError as exc:
            # Credential errors never contain values; they name files and keys.
            what = f"credential {target.credential!r} is not usable: {exc}"
        if what is not None or credential is None:
            what = what or f"credential {target.credential!r} did not resolve"
            raise SnmpSessionError(messages.collector(SnmpErrorKind.CREDENTIAL, target.label, what))
        return credential


def _check_source(target: SnmpTarget) -> None:
    """Fail early when the source address cannot be bound on this host.

    Args:
        target: The agent, with its optional source address.

    Returns:
        None

    Raises:
        SnmpSessionError: ``TRANSPORT`` if binding the address fails.
    """
    if target.source_address is None:
        return
    family = socket.AF_INET6 if ":" in target.source_address else socket.AF_INET
    what: str | None = None
    with socket.socket(family, socket.SOCK_DGRAM) as probe:
        try:
            probe.bind((target.source_address, 0))  # local only: no packet is sent
        except OSError as exc:
            what = f"cannot send from {target.source_address} ({exc.strerror or 'bind failed'})"
    if what is not None:
        raise SnmpSessionError(messages.collector(SnmpErrorKind.TRANSPORT, target.label, what))
