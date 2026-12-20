"""E.48, SEC-019: vakr-api closes a connection whose request is late, on both listeners.

A uvicorn server runs a small app with vakr's protocols, with the request's
limit cut to ``LIMIT`` seconds. A client that sends its head one byte every
``GAP`` seconds is closed with no answer soon after the limit, on loopback
TCP and on the local socket, while another connection is served meanwhile.
So is a client that sends its whole head and holds its body back. A normal
request, a second one on the same kept-open connection, and a prompt body all
pass; after each answer the clock starts again.

Dependencies:
    uvicorn; vakr.api.peer; tests.unit.api.api_testkit (``serving``).

Example:
    $ uv run pytest tests/unit/api/test_api_header_limit.py
"""

import os
import select
import socket
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from tests.unit.api.api_testkit import serving
from vakr.api.context import account_name
from vakr.api.peer import HeaderLimitProtocol, peer_protocol
from vakr.app.api.listeners import open_tcp, open_unix
from vakr.auth import LocalGroups

LIMIT = 0.5
GAP = 0.1
"""The request's limit in this test, and the time between two bytes of a slow head."""
REQUEST = b"GET /x HTTP/1.1\r\nHost: vakr.example.net\r\nX-Note: made-up\r\n\r\n"
"""At ``GAP``, this head takes 6 s: far beyond the limit."""
SLOW_POST = b"POST /x HTTP/1.1\r\nHost: vakr.example.net\r\nContent-Length: 9\r\n\r\n"


class QuickProtocol(HeaderLimitProtocol):
    """The TCP listener's protocol with the test's limit."""

    header_limit_s = LIMIT


def _quick_peer() -> type[HeaderLimitProtocol]:
    """Make the socket listener's protocol with the test's limit.

    Args:
        None

    Returns:
        type[HeaderLimitProtocol]: ``PeerProtocol`` with ``LIMIT``.

    Raises:
        None
    """
    protocol = peer_protocol(LocalGroups(admin_gid=None, operator_gid=os.getgid()), account_name)
    protocol.header_limit_s = LIMIT  # a class of its own, made by this call
    return protocol


async def _app(
    _scope: dict[str, Any], receive: Callable[..., Any], send: Callable[..., Any]
) -> None:
    """Read the whole body, then answer 200 with how many bytes came.

    Args:
        _scope: The ASGI scope (every request is the same here).
        receive: Receive callable.
        send: Send callable.

    Returns:
        None

    Raises:
        None
    """
    size, more = 0, True
    while more:
        message = await receive()
        size += len(message.get("body", b""))
        more = message.get("more_body", False)
    body = str(size).encode()
    await send({"type": "http.response.start", "status": 200,
                "headers": [(b"content-length", str(len(body)).encode())]})  # fmt: skip
    await send({"type": "http.response.body", "body": body})


def _answer(sock: socket.socket) -> bytes:
    """Read one answer: its head and its body of ``Content-Length`` bytes.

    Args:
        sock: The connection.

    Returns:
        bytes: The answer.

    Raises:
        AssertionError: When the server closed first.
    """
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = sock.recv(4096)
        assert chunk, "the server closed the connection instead of answering"
        data += chunk
    head, _, body = data.partition(b"\r\n\r\n")
    length = int(head.lower().split(b"content-length: ")[1].split(b"\r\n")[0])
    while len(body) < length:
        body += sock.recv(4096)
    return head + b"\r\n\r\n" + body


def _trickle_until_closed(sock: socket.socket, data: bytes) -> tuple[float, bytes]:
    """Send ``data`` one byte every ``GAP`` seconds until the server closes.

    Args:
        sock: The connection.
        data: The bytes to send.

    Returns:
        tuple[float, bytes]: Seconds until the close, and what the server sent first.

    Raises:
        AssertionError: When the server never closed.
    """
    started = time.monotonic()
    for byte in data:
        try:
            sock.sendall(bytes([byte]))
            if select.select([sock], [], [], GAP)[0]:
                return time.monotonic() - started, sock.recv(4096)
        except ConnectionError:
            return time.monotonic() - started, b""
    raise AssertionError("the server let a head take longer than the limit")


def _check_listener(connect: Callable[[], socket.socket]) -> None:
    """A late head is closed with no answer; others pass; the clock starts after each answer.

    Args:
        connect: Opens a new connection to the listener.

    Returns:
        None

    Raises:
        None
    """
    with connect() as slow, connect() as other:
        opened = time.monotonic()
        slow.sendall(REQUEST[:5])
        other.sendall(REQUEST)  # served while the slow head waits: the clock never blocks
        assert _answer(other).startswith(b"HTTP/1.1 200 ")
        _, sent = _trickle_until_closed(slow, REQUEST[5:])
        took = time.monotonic() - opened
    assert sent == b""  # closed with no answer
    assert LIMIT - 0.05 <= took < LIMIT + 2  # the whole head would take 6 s
    with connect() as kept:
        kept.sendall(REQUEST)
        assert _answer(kept).startswith(b"HTTP/1.1 200 ")
        kept.sendall(REQUEST)  # a second request on the kept-open connection
        assert _answer(kept).startswith(b"HTTP/1.1 200 ")
        kept.sendall(SLOW_POST + b"body-9-by")  # a prompt body passes
        assert _answer(kept).endswith(b"\r\n\r\n9")
        took, sent = _trickle_until_closed(kept, REQUEST)  # the clock started at the answer
    assert sent == b""
    assert LIMIT / 2 <= took < LIMIT + 2
    with connect() as held:  # the whole head at once, and the body held back
        started = time.monotonic()
        held.sendall(SLOW_POST)
        assert select.select([held], [], [], LIMIT + 2)[0], "the server waited for the body"
        assert _closed(held)  # closed with no answer
    assert LIMIT - 0.05 <= time.monotonic() - started < LIMIT + 2


def _closed(sock: socket.socket) -> bool:
    """Tell whether the server closed the connection without an answer.

    Args:
        sock: A connection with data or an end to read.

    Returns:
        bool: True when it reads the end, or a reset, and no answer.

    Raises:
        None
    """
    try:
        return sock.recv(4096) == b""
    except ConnectionError:
        return True


def test_e48_tcp_closes_a_late_head_and_serves_the_rest() -> None:
    """E.48, SEC-019: on loopback TCP.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    listener = open_tcp("127.0.0.1", 0)
    port = listener.getsockname()[1]
    with serving(_app, listener, http=QuickProtocol):
        _check_listener(lambda: socket.create_connection(("127.0.0.1", port), timeout=10))


def test_e48_the_socket_closes_a_late_head_and_serves_the_rest(tmp_path: Path) -> None:
    """E.48, SEC-019: on the local socket, with the caller's account added as always.

    Args:
        tmp_path: Directory for the socket.

    Returns:
        None

    Raises:
        None
    """
    path = tmp_path / "api.sock"

    def connect() -> socket.socket:
        """Open a connection to the socket.

        Args:
            None

        Returns:
            socket.socket: Connected.

        Raises:
            OSError: When the socket refuses.
        """
        sock = socket.socket(socket.AF_UNIX)
        sock.settimeout(10)
        sock.connect(str(path))
        return sock

    with serving(_app, open_unix(path), http=_quick_peer()):
        _check_listener(connect)
