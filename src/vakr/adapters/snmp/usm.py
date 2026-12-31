"""SNMPv3 with USM: one credential's PySNMP engine, its sockets, and its agents.

PySNMP's v1arch API, which the SNMPv2c path uses, has no USM. Its v3arch
``SnmpEngine`` does: engine ID discovery, the time window, key
localization, and privacy (RFC 3414). ``UsmEngine`` wraps one engine with
one USM user; ``vakr.adapters.snmp.usm_registry`` keeps one per credential.

The engine learns and keeps each agent's engine ID and clock, and finds
them again when the agent reboots or changes its engine ID. PySNMP forgets
a learned engine ID after 300 s of open-socket time, and keeps a localized
key row and a clock for each agent engine ID, so an engine is rebuilt once
it has talked to ``MAX_PEERS`` agents or taken ``MAX_PEERS`` reports
(E.51): each report may teach it an engine ID. Its UDP socket for each
source address opens with the first session and closes with the last.
Replies from an address with no open session are dropped and counted, as
``GuardedDispatcher`` does for SNMPv2c; ``sender`` lets a session drop
a reply from another agent too.

Dependencies:
    logging: Fixed messages.
    pysnmp: The v3arch engine, USM, and UDP transports.
    vakr.adapters.snmp.guards: The sender check and the decode errors.
    vakr.credentials: The SNMPv3 credential and its protocols.

Safety:
    No log line, exception, or repr here holds a key or a datagram.

Example:
    >>> LEVELS[SecurityLevel.AUTH_PRIV]
    3
"""

import logging
from typing import Any

from pysnmp.carrier.asyncio.dgram import udp, udp6
from pysnmp.entity import config
from pysnmp.entity.engine import SnmpEngine
from pysnmp.error import PySnmpError
from pysnmp.proto import rfc1902

from vakr.adapters.snmp.guards import DECODE_ERRORS, sender_key
from vakr.credentials.model import SnmpV3Credential
from vakr.credentials.vocabulary import AuthProtocol, PrivProtocol, SecurityLevel

MAX_MESSAGE = 65_507  # the largest UDP datagram, and PySNMP's own default
MAX_PEERS = 4_096  # E.51: agents or handshakes of one engine before it is rebuilt
_LOG = logging.getLogger(__name__)
AUTH = {
    AuthProtocol.MD5: config.USM_AUTH_HMAC96_MD5,
    AuthProtocol.SHA: config.USM_AUTH_HMAC96_SHA,
    AuthProtocol.SHA224: config.USM_AUTH_HMAC128_SHA224,
    AuthProtocol.SHA256: config.USM_AUTH_HMAC192_SHA256,
    AuthProtocol.SHA384: config.USM_AUTH_HMAC256_SHA384,
    AuthProtocol.SHA512: config.USM_AUTH_HMAC384_SHA512,
}
# AES-192 and AES-256 extend the key as Cisco IOS XE does (PySNMP's
# usmAesCfb192Protocol and usmAesCfb256Protocol), E.51.
PRIV = {
    PrivProtocol.DES: config.USM_PRIV_CBC56_DES,
    PrivProtocol.AES128: config.USM_PRIV_CFB128_AES,
    PrivProtocol.AES192: config.USM_PRIV_CFB192_AES,
    PrivProtocol.AES256: config.USM_PRIV_CFB256_AES,
}
LEVELS = {
    SecurityLevel.NO_AUTH_NO_PRIV: 1,
    SecurityLevel.AUTH_NO_PRIV: 2,
    SecurityLevel.AUTH_PRIV: 3,
}

type PeerKey = tuple[str, int]


class UsmEngine:
    """One credential's PySNMP engine, its sockets, and the agents it talks to.

    Attributes:
        engine: PySNMP's engine.
        user: The USM user name, as PySNMP wants it.
        level: The security level, 1 to 3.
        fingerprint: The credential's keyed hash.
        sessions: Sessions open on this engine.
        reports: Reports PySNMP matched to a request; each may add an engine ID.
        sender: The agent whose datagram PySNMP handles now, else None.
        unexpected: Datagrams dropped because no session waits on the sender.
        malformed: Datagrams dropped because they could not be decoded.
    """

    def __init__(self, engine: SnmpEngine, credential: SnmpV3Credential, mark: bytes) -> None:
        """Wrap a built engine.

        Args:
            engine: The engine from ``_build``.
            credential: The credential it was built for.
            mark: The credential's fingerprint.

        Returns:
            None

        Raises:
            None
        """
        self.engine = engine
        self.user = rfc1902.OctetString(credential.username.encode("utf-8"))
        self.level = LEVELS[credential.security_level]
        self.fingerprint = mark
        self.sessions = 0
        self.unexpected = 0
        self.malformed = 0
        self.reports = 0
        self.sender: PeerKey | None = None
        self._name = credential.name
        self._seen: set[PeerKey] = set()
        self._open: dict[PeerKey, int] = {}
        self._domains: dict[tuple[str, str | None], tuple[int, ...]] = {}
        self._users: dict[tuple[int, ...], int] = {}

    def limit_answers(self, limit: int) -> None:
        """Set the ``msgMaxSize`` of the next message (RFC 3412 section 6, E.74).

        An agent must not answer with more, so it cuts a GETBULK answer there
        and answers ``tooBig`` to a GET.

        Args:
            limit: The largest answer to accept, in bytes.

        Returns:
            None

        Raises:
            None
        """
        (size,) = self.engine.get_mib_builder().import_symbols(
            "__SNMP-FRAMEWORK-MIB", "snmpEngineMaxMessageSize"
        )
        if int(size.syntax) != limit:
            size.syntax = size.syntax.clone(limit)

    def __repr__(self) -> str:
        """Describe the engine by its credential name only.

        Args:
            None

        Returns:
            str: For example ``UsmEngine('network-v3', sessions=2)``.

        Raises:
            None
        """
        return f"UsmEngine({self._name!r}, sessions={self.sessions})"

    @property
    def worn(self) -> bool:
        """Return whether the engine has seen more agents or engine IDs than E.51 allows.

        Args:
            None

        Returns:
            bool: True once it should be rebuilt.

        Raises:
            None
        """
        # PySNMP learns engine IDs only from reports, so they bound its rows:
        # an upper bound, as a report of a known engine ID counts too.
        return max(len(self._seen), self.reports) > MAX_PEERS

    def attach(self, peer: PeerKey, source: str | None) -> tuple[int, ...]:
        """Open the socket for this source if needed, and expect replies from ``peer``.

        Args:
            peer: The agent's resolved address and port.
            source: The local address to send from, or None.

        Returns:
            tuple[int, ...]: The transport domain to send on.

        Raises:
            PySnmpError: If PySNMP cannot open the socket.
        """
        family = "6" if ":" in peer[0] else "4"
        domain = self._domains.get((family, source))
        if domain is None:
            base = udp6.DOMAIN_NAME if family == "6" else udp.DOMAIN_NAME
            domain = self._domains[(family, source)] = (*base, len(self._domains) + 1)
        if not self._users.get(domain):
            kind = udp6.Udp6AsyncioTransport if family == "6" else udp.UdpAsyncioTransport
            iface = None if source is None else (source, 0)
            config.add_transport(self.engine, domain, kind().open_client_mode(iface))
            dispatcher = self.engine.transport_dispatcher
            dispatcher.unregister_recv_callback()
            dispatcher.register_recv_callback(self._receive)
        self._users[domain] = self._users.get(domain, 0) + 1
        self._open[peer] = self._open.get(peer, 0) + 1
        self._seen.add(peer)
        return domain

    def detach(self, peer: PeerKey, domain: tuple[int, ...]) -> None:
        """Undo one ``attach``; the socket closes with its last session.

        Args:
            peer: The agent.
            domain: The domain ``attach`` returned.

        Returns:
            None

        Raises:
            None
        """
        left = self._open.get(peer, 1) - 1
        if left:
            self._open[peer] = left
        else:
            self._open.pop(peer, None)
        users = self._users.get(domain, 1) - 1
        self._users[domain] = users
        if users == 0:
            try:
                transport = config.delete_transport(self.engine, domain)
                if transport is not None:  # PySNMP unregisters it but leaves its socket open
                    transport.close_transport()
            except PySnmpError, AttributeError, RuntimeError, OSError:
                _LOG.debug(
                    "PySNMP raised while closing an SNMPv3 socket; it is closed anyway",
                    extra={"event_id": "snmp.close_failed"},
                )

    def _receive(self, _dispatcher: Any, domain: Any, address: Any, whole: bytes) -> Any:
        """Hand a datagram to PySNMP if a session waits on its sender and it decodes.

        Args:
            _dispatcher: PySNMP's transport dispatcher.
            domain: The transport domain.
            address: The sender's address tuple.
            whole: The raw datagram.

        Returns:
            Any: PySNMP's result, or None for a dropped datagram.

        Raises:
            None
        """
        sender = sender_key(address)
        if sender not in self._open:
            self.unexpected += 1
            _LOG.debug(
                "ignored an SNMPv3 datagram from an address no session waits on",
                extra={"event_id": "snmp.unexpected_datagram"},
            )
            return None
        self.sender = sender  # PySNMP calls the request's callback inside receive_message
        try:
            return self.engine.message_dispatcher.receive_message(
                self.engine, domain, address, whole
            )
        except DECODE_ERRORS:
            # Neither the datagram nor the library's text is logged: either may hold key material.
            self.malformed += 1
            _LOG.warning(
                "discarded an undecodable SNMPv3 answer",
                extra={"event_id": "snmp.undecodable_answer"},
            )
            return None
        finally:
            self.sender = None
