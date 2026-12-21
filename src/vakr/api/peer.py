"""vakr-api's h11 protocol: the request's time limit, and the socket's caller (E.12, E.48).

Both listeners use ``HeaderLimitProtocol``: a connection whose request line,
headers and body have not all come within ``HEADER_LIMIT_S`` (10 s) is closed
with no answer. uvicorn has no such limit, so without it a client on the same
host that sends its head a byte at a time, or sends its head and holds its
body back, would hold a connection for good: vakr's middleware reads every
body before it routes or checks a login. The clock starts when the
connection opens, and again after each answer on a kept-open connection; it
stops when the whole request is in. A body is at most ``api.max_body_bytes``.

``vakr tui`` and the CLI on the monitoring node call the API over
``/run/vakr/api.sock`` without a password. The kernel reports the
connecting process's UID and groups (``SO_PEERCRED``, ``SO_PEERGROUPS``)
once per connection; ``vakr.auth.role_for_peer`` turns them into a role:
root and members of ``vakr-admin`` are admins, members of ``vakr-view`` and
``vakr`` are operators, and everyone else is refused, on every endpoint.

The socket's server uses ``PeerProtocol``, which adds a ``SocketPeer`` to
each request's scope. The TCP listener uses ``HeaderLimitProtocol`` alone,
so a network client can never present peer credentials: the scope key is
not something any header can set. No cookie, kiosk token, or
CSRF token is consulted on the socket; there is no browser on it.

Dependencies:
    uvicorn.protocols.http.h11_impl: The HTTP/1.1 protocol extended here.
    vakr.auth: Peer credentials and the role rule.

Safety:
    Only kernel-reported numbers are trusted. The credential read and the
    account-name lookup (NSS) run in a worker thread, once per connection.
    The request's clock is one event-loop timer per connection: it never blocks.

Example:
    >>> SocketPeer(sock=None).principal is None
    True
"""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import h11
from uvicorn.protocols.http.h11_impl import H11Protocol

from vakr.api.keys import PEER_KEY
from vakr.api.settings import HEADER_LIMIT_S
from vakr.auth import (
    LocalGroups,
    Principal,
    PrincipalKind,
    read_peer_credentials,
    role_for_peer,
)
from vakr.domain.users import Role

_LOG = logging.getLogger(__name__)
_WAITING = (h11.IDLE, h11.SEND_BODY)
"""The client's states while vakr waits for its request: no head yet, or the body's rest."""


@dataclass(slots=True)
class SocketPeer:
    """The process on the other end of one socket connection.

    Attributes:
        sock: The connection's socket (asyncio's transport socket).
        principal: The caller once resolved; ``None`` until then, or when refused.
        resolved: Whether the credentials have been read.
        uid: The peer's UID, once read (for the refusal message).
    """

    sock: Any
    principal: Principal | None = None
    resolved: bool = False
    uid: int | None = None


class HeaderLimitProtocol(H11Protocol):
    """h11 that closes a connection whose request is late (E.48).

    Attributes:
        header_limit_s: Seconds for the request line, every header and the body.
    """

    header_limit_s: float = HEADER_LIMIT_S
    _clock: asyncio.TimerHandle | None = None

    def connection_made(self, transport: Any) -> None:  # uvicorn types it as asyncio.Transport
        """Start the connection, and the clock of its first request.

        Args:
            transport: The connection's transport.

        Returns:
            None

        Raises:
            None
        """
        super().connection_made(transport)
        self._watch_request()

    def connection_lost(self, exc: Exception | None) -> None:
        """Stop the clock with the connection.

        Args:
            exc: Why the connection ended, or ``None``.

        Returns:
            None

        Raises:
            None
        """
        self._stop_clock()
        super().connection_lost(exc)

    def handle_events(self) -> None:
        """Read what came, then start or stop the clock.

        uvicorn's ``on_response_complete`` calls this too, once a kept-open
        connection is ready for its next request: so the clock starts again there.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        super().handle_events()
        self._watch_request()

    def _watch_request(self) -> None:
        """Run the clock while the connection waits for a request, or for the rest of its body.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        waiting = self.conn.their_state in _WAITING and not self.transport.is_closing()
        if waiting and self._clock is None:
            self._clock = self.loop.call_later(self.header_limit_s, self._late)
        elif not waiting:
            self._stop_clock()

    def _stop_clock(self) -> None:
        """Stop the clock, if it runs.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        if self._clock is not None:
            self._clock.cancel()
            self._clock = None

    def _late(self) -> None:
        """Close the connection with no answer: its request is late.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        self._clock = None
        _LOG.debug(
            "closed a connection whose request took over %g s",
            self.header_limit_s,
            extra={"event_id": "api.header_timeout"},
        )
        self.transport.close()


def peer_principal(
    sock: Any, groups: LocalGroups, name_of: Callable[[int], str]
) -> tuple[Principal | None, int | None]:
    """Read a connection's peer credentials and decide its role (blocking).

    Args:
        sock: The connected Unix socket.
        groups: GIDs of ``vakr-admin``, ``vakr``, and ``vakr-view`` on this host.
        name_of: UID to account name, for the audit actor ``local:<name>``.

    Returns:
        tuple[Principal | None, int | None]: The principal (``None`` when refused)
        and the peer UID (``None`` when unreadable).

    Raises:
        None
    """
    try:
        creds = read_peer_credentials(sock)
    except OSError:
        return None, None
    role: Role | None = role_for_peer(creds.uid, (creds.gid, *creds.groups), groups)
    if role is None:
        return None, creds.uid
    return Principal(PrincipalKind.LOCAL, f"local:{name_of(creds.uid)}", role), creds.uid


def peer_protocol(groups: LocalGroups, name_of: Callable[[int], str]) -> type[HeaderLimitProtocol]:
    """Build the socket listener's protocol class for this host's vakr groups.

    Args:
        groups: GIDs of ``vakr-admin``, ``vakr``, and ``vakr-view``, resolved once at startup.
        name_of: UID to account name.

    Returns:
        type[HeaderLimitProtocol]: The protocol class for uvicorn's ``http`` setting.

    Raises:
        None
    """

    class PeerProtocol(HeaderLimitProtocol):
        """The request's limit, and the connection's ``SocketPeer`` in every request scope."""

        def connection_made(self, transport: Any) -> None:  # uvicorn types it as asyncio.Transport
            """Start a connection and wrap the app to attach its peer.

            Args:
                transport: The connection's transport.

            Returns:
                None

            Raises:
                None
            """
            super().connection_made(transport)
            peer = SocketPeer(transport.get_extra_info("socket"))
            inner = self.app

            async def with_peer(scope: Any, receive: Any, send: Any) -> None:
                """Resolve the peer once, then hand the request on with it attached.

                Args:
                    scope: The ASGI scope.
                    receive: Receive callable.
                    send: Send callable.

                Returns:
                    None

                Raises:
                    None
                """
                if scope["type"] == "http":
                    if not peer.resolved:
                        found = await asyncio.to_thread(peer_principal, peer.sock, groups, name_of)
                        peer.principal, peer.uid = found
                        peer.resolved = True
                    scope[PEER_KEY] = peer
                await inner(scope, receive, send)

            self.app = with_peer

    return PeerProtocol
