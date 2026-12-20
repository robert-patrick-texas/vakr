"""A time limit for a step that waits on the peer as a whole: a header, or the TLS handshake.

A socket timeout bounds each read alone. A server, or a proxy, that sends its
header, or its part of the TLS handshake, one byte at a time never trips it,
and would hold the caller until the service's own end (EGRESS-001). ``within``
bounds such a step as a whole: a timer thread shuts the socket down when the
limit passes, so the blocked read returns at once, and the block fails with
``TimeoutError``, which the callers turn into an ``EgressError`` that names
the host. The caller passes the limit; this module has no default of its own.

Dependencies:
    threading: The timer.

Safety:
    The timer only shuts the socket down. It never reads, writes or closes
    it, so the TLS state stays with the thread that reads. A timer that never
    fires costs one sleeping thread, stopped when the block ends.

Example:
    >>> with within(conn.sock, 10.0):  # doctest: +SKIP
    ...     reply = conn.getresponse()
    >>> with within(tls, 10.0, "the TLS handshake"):  # doctest: +SKIP
    ...     tls.do_handshake()
"""

import contextlib
import socket
import threading
from collections.abc import Generator


@contextlib.contextmanager
def within(
    sock: socket.socket, limit: float | None, what: str = "the answer's header"
) -> Generator[None]:
    """Fail the block when it takes longer than ``limit`` seconds.

    Args:
        sock: The connection that the block reads; it must stay open through the block.
        limit: Seconds for the whole block, or ``None`` for no limit.
        what: The step, for the message.

    Returns:
        Generator[None]: The block's context.

    Raises:
        TimeoutError: When the limit passed; then the socket is shut down.
    """
    if limit is None:
        yield
        return
    late = threading.Event()
    timer = threading.Timer(limit, _cut, (sock, late))
    timer.daemon = True
    timer.start()
    try:
        yield
    except Exception:
        if not late.is_set():  # a failure of its own, not the cut
            raise
    finally:
        timer.cancel()
        timer.join()  # it can no longer fire, so ``late`` is final
    if late.is_set():  # also when the header came just as the timer cut the socket
        raise TimeoutError(f"{what} took longer than {limit:g} s")


def _cut(sock: socket.socket, late: threading.Event) -> None:
    """Mark the block late, then wake its blocked read.

    Args:
        sock: The connection.
        late: Set before the cut, so the reader sees it with the error.

    Returns:
        None

    Raises:
        None
    """
    late.set()
    # The plain socket's shutdown: SSLSocket's own also drops the TLS state that the
    # reading thread still uses.
    with contextlib.suppress(OSError):  # already closed: the block ended as the timer fired
        socket.socket.shutdown(sock, socket.SHUT_RDWR)
