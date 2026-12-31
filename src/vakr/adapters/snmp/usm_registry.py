"""SNMPv3 engines kept per credential, and the sessions that use them (SNMP-001, E.51).

Building a PySNMP v3arch engine with its user costs about 70 ms and 1 MB,
and turning each passphrase into a master key hashes 1 MB. So vakr builds
one engine per SNMPv3 credential, in a worker thread so the event loop never
waits, and keeps it for every later session with that credential. A changed
credential gets a new engine. At most ``MAX_ENGINES`` are kept: idle ones
go oldest first.

Dependencies:
    asyncio, hashlib, secrets: Off-loop builds and change detection.
    pysnmp: The engine and its key services.
    vakr.adapters.snmp: Messages, the engine wrapper, and the transport.

Safety:
    The engine gets master keys, never a passphrase: PySNMP keeps a
    passphrase it is given in a table. A credential is compared with a keyed
    hash (BLAKE2b with a random key for this process), so no passphrase is
    kept here. Errors name the credential, never a value.

Example:
    >>> UsmEngines()
    UsmEngines(engines=0)
"""

import asyncio
import hashlib
import secrets
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from pyasn1.error import PyAsn1Error
from pysnmp.entity import config
from pysnmp.entity.engine import SnmpEngine
from pysnmp.error import PySnmpError

from vakr.adapters.snmp import messages
from vakr.adapters.snmp.usm import AUTH, MAX_MESSAGE, PRIV, PeerKey, UsmEngine
from vakr.adapters.snmp.usm_transport import UsmTransport
from vakr.credentials.model import SnmpV3Credential
from vakr.ports.snmp import SnmpErrorKind, SnmpSessionError, SnmpTarget

MAX_ENGINES = 32  # E.51: SNMPv3 credentials with a kept engine
_KEY = secrets.token_bytes(32)  # this process only; never stored


def fingerprint(credential: SnmpV3Credential) -> bytes:
    """Return a keyed hash of everything that makes the credential, secrets too.

    Args:
        credential: The credential.

    Returns:
        bytes: A digest that only this process can reproduce.

    Raises:
        None
    """
    digest = hashlib.blake2b(key=_KEY, digest_size=32)
    keys = [s.reveal() if s else "" for s in (credential.auth_secret, credential.privacy_secret)]
    names = (credential.username, credential.security_level, credential.auth_protocol)
    for text in (*names, credential.privacy_protocol, *keys):
        data = str(text).encode("utf-8")
        digest.update(len(data).to_bytes(4) + data)
    return digest.digest()


def _build(credential: SnmpV3Credential) -> SnmpEngine:
    """Build an engine with the credential's user; slow, so run in a thread.

    Args:
        credential: The credential.

    Returns:
        SnmpEngine: An engine with no transport yet.

    Raises:
        PySnmpError: If PySNMP refuses a protocol or key.
        PyAsn1Error: If PySNMP refuses a value, such as a long user name.
    """
    engine = SnmpEngine()
    auth = AUTH.get(credential.auth_protocol, config.USM_AUTH_NONE)
    priv = PRIV.get(credential.privacy_protocol, config.USM_PRIV_NONE)
    auth_key = priv_key = None
    if credential.auth_secret is not None:
        auth_key = config.AUTH_SERVICES[auth].hash_passphrase(credential.auth_secret.reveal())
    if credential.privacy_secret is not None:
        priv_key = config.PRIV_SERVICES[priv].hash_passphrase(
            auth, credential.privacy_secret.reveal()
        )
    config.add_v3_user(
        engine,
        credential.username,
        auth,
        auth_key,
        priv,
        priv_key,
        authKeyType=config.USM_KEY_TYPE_MASTER,
        privKeyType=config.USM_KEY_TYPE_MASTER,
    )
    return engine


class UsmEngines:
    """Keeps one ``UsmEngine`` per SNMPv3 credential name, bounded by ``MAX_ENGINES``."""

    def __init__(self) -> None:
        """Create an empty registry.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        self._engines: dict[str, UsmEngine] = {}
        self._lock = asyncio.Lock()

    def __repr__(self) -> str:
        """Count the kept engines.

        Args:
            None

        Returns:
            str: For example ``UsmEngines(engines=1)``.

        Raises:
            None
        """
        return f"UsmEngines(engines={len(self._engines)})"

    async def acquire(self, credential: SnmpV3Credential) -> UsmEngine:
        """Return the credential's engine, building it off the event loop if needed.

        Args:
            credential: The resolved credential.

        Returns:
            UsmEngine: An engine with one more session counted.

        Raises:
            PySnmpError: If PySNMP refuses the credential's protocols or keys.
            PyAsn1Error: If PySNMP refuses one of its values.
        """
        mark = fingerprint(credential)
        async with self._lock:
            usm = self._engines.pop(credential.name, None)
            if usm is not None and (usm.fingerprint != mark or usm.worn):
                usm = None  # its open sessions finish on it; nothing new starts there
            if usm is None:
                usm = UsmEngine(await asyncio.to_thread(_build, credential), credential, mark)
            self._engines[credential.name] = usm  # newest last: the bound drops the oldest
            usm.sessions += 1
            idle = [name for name, kept in self._engines.items() if not kept.sessions]
            for name in idle[: max(0, len(self._engines) - MAX_ENGINES)]:
                del self._engines[name]
            return usm

    def release(self, usm: UsmEngine) -> None:
        """Count one session less on ``usm``.

        Args:
            usm: An engine from ``acquire``.

        Returns:
            None

        Raises:
            None
        """
        usm.sessions -= 1


@asynccontextmanager
async def open_v3(
    engines: UsmEngines, credential: SnmpV3Credential, peer: PeerKey, target: SnmpTarget,
    limit: int = MAX_MESSAGE,
) -> AsyncGenerator[UsmTransport]:  # fmt: skip
    """Open an SNMPv3 transport to the agent on the credential's engine.

    Args:
        engines: The factory's registry.
        credential: The resolved SNMPv3 credential.
        peer: The agent's resolved address and port.
        target: The agent, for its source address, context, and label.
        limit: The largest answer that the agent may send (E.74).

    Returns:
        AsyncGenerator[UsmTransport]: Yields the transport once.

    Raises:
        SnmpSessionError: ``CREDENTIAL`` if PySNMP refuses the credential,
            ``TRANSPORT`` if it cannot open the socket.
    """
    what: str | None = None
    try:
        usm = await engines.acquire(credential)
    except PySnmpError, PyAsn1Error:  # the library's text may hold a value: not kept
        what = f"PySNMP cannot use credential {credential.name!r}"
    if what is not None:
        raise SnmpSessionError(messages.collector(SnmpErrorKind.CREDENTIAL, target.label, what))
    del credential  # the engine holds master keys only
    try:
        domain = usm.attach(peer, target.source_address)
    except PySnmpError, OSError:
        what = "PySNMP could not open a UDP socket for the agent"
    if what is not None:
        engines.release(usm)
        raise SnmpSessionError(messages.collector(SnmpErrorKind.TRANSPORT, target.label, what))
    try:
        yield UsmTransport(usm, domain, peer, target.context or "", target.label, limit)
    finally:
        usm.detach(peer, domain)
        engines.release(usm)
