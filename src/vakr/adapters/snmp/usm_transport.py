"""The PySNMP SNMPv3 transport: single PDU attempts through a USM engine (SNMP-001).

``UsmTransport`` implements the same ``PduTransport`` seam as the SNMPv2c
transport, so the request engine's rules hold for both versions: one request
in flight per device, complete-attempt retries, size halving, and the counts
(SNMP-011, SNMP-012, SNMP-017, SNMP-018).

One attempt may take up to three exchanges inside its timeout (E.51): the
first finds the agent's engine ID (RFC 3414 section 4), and a reply outside
the time window gets one more after PySNMP has set the clock from it. A
second such report, an unknown user, a wrong key, an unknown context, or a
security level the agent refuses is a credential problem, never the device
being down (blueprint 4.3).

Dependencies:
    asyncio: The attempt's deadline and the reply future.
    pysnmp: PDUs and error indications.
    vakr.adapters.snmp: Codec, messages, the PDU seam, and the USM engine.

Safety:
    Messages name the credential, never a key or passphrase. The context
    name is at most 32 octets (``SnmpTarget``) and shown with ``repr``.

Example:
    >>> _report_text(errind.ReportPduReceived("1.3.6.1.6.3.12.1.5.0"))
    'the device does not know the context'
"""

import asyncio
from functools import partial
from typing import Any

from pyasn1.error import PyAsn1Error
from pysnmp.error import PySnmpError
from pysnmp.proto import errind, rfc1902
from pysnmp.proto.api import v2c
from pysnmp.proto.error import StatusInformation

from vakr.adapters.snmp import messages
from vakr.adapters.snmp.codec import decode_varbind, request_pdu
from vakr.adapters.snmp.pdu import Pdu, PduError, Reply
from vakr.adapters.snmp.transport import GRACE_S, _reason, require_socket
from vakr.adapters.snmp.usm import MAX_MESSAGE, PeerKey, UsmEngine
from vakr.ports.snmp import SnmpError, SnmpErrorKind

_HANDSHAKE = (errind.UnknownEngineID, errind.NotInTimeWindow)
_CREDENTIAL = {
    errind.UnknownUserName: "the device does not know the user",
    errind.WrongDigest: "authentication failed: the passphrase or protocol does not match",
    errind.DecryptionError: "decryption failed: the privacy passphrase or protocol does not match",
    errind.UnsupportedSecurityLevel: "the device refuses this security level for the user",
    errind.NotInTimeWindow: "the device's replies stay outside the time window",
    errind.UnknownEngineID: "the device's engine ID could not be learned",
    errind.UnknownSecurityName: "the SNMPv3 user is not set up in the collector",
}
_REPORTS = {
    "1.3.6.1.6.3.12.1.4.0": "the device cannot use the context now",
    "1.3.6.1.6.3.12.1.5.0": "the device does not know the context",
}


def _report_text(indication: Any) -> str:
    """Name an error indication that PySNMP has no class of its own for.

    Args:
        indication: PySNMP's error indication.

    Returns:
        str: What the agent refused, in plain words.

    Raises:
        None
    """
    for oid, text in _REPORTS.items():
        if oid in str(indication):
            return text
    return "the device refused the request with an SNMPv3 report"


class UsmTransport:
    """Sends single SNMPv3 PDU attempts to one agent (``PduTransport``)."""

    def __init__(
        self, usm: UsmEngine, domain: tuple[int, ...], peer: PeerKey, context: str, label: str,
        limit: int = MAX_MESSAGE,
    ) -> None:  # fmt: skip
        """Bind an engine, its socket, and the agent together.

        Args:
            usm: The credential's engine.
            domain: The transport domain ``UsmEngine.attach`` returned.
            peer: The agent's resolved address and port.
            context: The SNMPv3 context name; empty for the default context.
            label: The agent as ``address:port``.
            limit: The largest answer that the agent may send (E.74).

        Returns:
            None

        Raises:
            None
        """
        self._usm: UsmEngine | None = usm
        self._domain = domain
        self._peer = peer
        self._context = rfc1902.OctetString(context.encode("utf-8"))
        self._label = label
        self._limit = limit

    def __repr__(self) -> str:
        """Describe the transport by its agent only.

        Args:
            None

        Returns:
            str: For example ``UsmTransport(192.0.2.1:161)``.

        Raises:
            None
        """
        return f"UsmTransport({self._label})"

    def forget(self) -> None:
        """Drop the engine; later sends fail as a collector problem.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        self._usm = None

    async def send(self, pdu: Pdu, timeout_s: float) -> Reply | None:
        """Send one attempt, with the RFC 3414 handshakes inside its timeout.

        Args:
            pdu: The request.
            timeout_s: Seconds the whole attempt may take.

        Returns:
            Reply | None: The decoded reply, or None on timeout.

        Raises:
            PduError: ``CREDENTIAL`` for a USM refusal, ``TRANSPORT`` when
                the request could not be sent, the socket is not open, or the
                session closed, ``MALFORMED`` for an unusable reply.
        """
        usm = self._usm
        if usm is None:
            what = "the session was already closed"
            raise PduError(messages.collector(SnmpErrorKind.TRANSPORT, self._label, what))
        seen: set[type] = set()
        try:
            async with asyncio.timeout(timeout_s):
                while True:
                    indication, response = await self._exchange(usm, pdu, timeout_s)
                    step = type(indication)
                    if not isinstance(indication, _HANDSHAKE) or step in seen:
                        break
                    seen.add(step)  # each handshake once per attempt (E.51)
        except TimeoutError:
            indication, response = errind.requestTimedOut, None
        if indication is None:
            return self._reply(response)
        if isinstance(indication, errind.RequestTimedOut):
            require_socket(usm.engine.transport_dispatcher, self._domain, self._label)
            return None
        raise PduError(self._refusal(indication))

    async def _exchange(self, usm: UsmEngine, pdu: Pdu, timeout_s: float) -> tuple[Any, Any]:
        """Send one SNMPv3 message and wait for PySNMP's answer to it.

        Args:
            usm: The credential's engine.
            pdu: The request.
            timeout_s: Seconds PySNMP keeps the request; vakr's deadline is shorter.

        Returns:
            tuple[Any, Any]: PySNMP's error indication (None on success) and
            the response PDU.

        Raises:
            PduError: ``TRANSPORT`` if PySNMP cannot send the message.
        """
        request = request_pdu(pdu)
        usm.limit_answers(self._limit)  # agents share the engine; nothing awaits before the send
        engine = usm.engine
        answer: asyncio.Future[tuple[Any, Any]] = asyncio.get_running_loop().create_future()
        done = partial(self._take, usm, answer)
        ticks = (timeout_s + GRACE_S) / engine.transport_dispatcher.get_timer_resolution()
        failed: str | None = None
        try:
            engine.message_dispatcher.send_pdu(
                engine, self._domain, self._peer, 3, 3, usm.user, usm.level,
                None, self._context, 1, request, True, ticks, done, None,
            )  # fmt: skip
        except StatusInformation as status:
            return status.get("errorIndication"), None
        except (PySnmpError, PyAsn1Error, OSError) as exc:
            failed = f"the SNMP request could not be sent ({_reason(exc)})"
        if failed is not None:
            # Raised outside the handler, as the SNMPv2c transport does: the
            # library exception's frames hold the encoded message.
            raise PduError(messages.collector(SnmpErrorKind.TRANSPORT, self._label, failed))
        indication, response = await answer
        sent = v2c.apiPDU.get_request_id(request)
        if response is not None and v2c.apiPDU.get_request_id(response) != sent:
            return "mismatch", None
        return indication, response

    def _take(self, usm: UsmEngine, answer: asyncio.Future[tuple[Any, Any]], *args: Any) -> None:
        """Take PySNMP's answer once, from this agent only (E.51).

        PySNMP matches a reply by its message ID alone, so a reply from
        another agent of this engine is dropped and counted. A late
        callback, and PySNMP's own timeout, find the future done.

        Args:
            usm: The credential's engine.
            answer: Where the answer goes.
            *args: PySNMP's callback arguments; [4] is the security level,
                [6] the context, [8] the PDU, [9] the status.

        Returns:
            None

        Raises:
            None
        """
        sender, status, response = usm.sender, args[9], args[8]
        if sender is not None and status:  # a report: it may teach PySNMP an engine ID
            usm.reports += 1
        if answer.done():
            return
        if sender != self._peer:
            if sender is not None:
                usm.unexpected += 1
            return
        if status:
            answer.set_result((status.get("errorIndication"), None))
        elif args[4] != usm.level or args[6] != self._context:
            answer.set_result(("mismatch", None))
        else:
            answer.set_result((None, response))

    def _reply(self, response: Any) -> Reply:
        """Decode a response PDU into port types.

        Args:
            response: PySNMP's response PDU.

        Returns:
            Reply: Status, index, and varbinds.

        Raises:
            PduError: ``MALFORMED`` for a value of an unknown type.
        """
        status = int(v2c.apiPDU.get_error_status(response))
        index = int(v2c.apiPDU.get_error_index(response, muteErrors=True))
        binds = v2c.apiPDU.get_varbinds(response)
        return Reply(status, index, tuple(decode_varbind(n, v, self._label) for n, v in binds))

    def _refusal(self, indication: Any) -> SnmpError:
        """Turn a USM refusal or a library failure into an explicit error.

        Args:
            indication: PySNMP's error indication, or ``"mismatch"``.

        Returns:
            SnmpError: ``CREDENTIAL``, ``MALFORMED``, or ``TRANSPORT``.

        Raises:
            None
        """
        if indication == "mismatch":
            return messages.malformed(self._label, "a reply that does not match the request")
        text = _CREDENTIAL.get(type(indication))
        if text is None and isinstance(indication, errind.ReportPduReceived):
            text = _report_text(indication)
        if text is None:
            what = "the SNMP library stopped the request"
            return messages.collector(SnmpErrorKind.TRANSPORT, self._label, what)
        if self._context:
            name = bytes(self._context).decode("utf-8", "replace")
            text = text.replace("the context", f"context {name!r}")
        return messages.collector(SnmpErrorKind.CREDENTIAL, self._label, text)
