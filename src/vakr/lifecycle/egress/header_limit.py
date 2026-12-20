"""A time limit for the header of an answer: its status line and every header (EGRESS-001).

A socket timeout bounds each read alone. A server, or a proxy, that sends its
header one byte at a time never trips it, and would hold the caller until the
service's own end. ``header_within`` bounds the reading of a header as a
whole: a timer thread shuts the socket down when the limit passes, so the
blocked read returns at once, and the block fails with ``TimeoutError``,
which the callers turn into an ``EgressError`` that names the host. The
caller passes the limit; this module has no default of its own.

Dependencies:
    threading: The timer.

Safety:
    The timer only shuts the socket down. It never reads, writes or closes
    it, so the TLS state stays with the thread that reads. A timer that never
    fires costs one sleeping thread, stopped when the block ends.

Example:
    >>> with header_within(conn.sock, 10.0):  # doctest: +SKIP
    ...     reply = conn.getresponse()
"""

import contextlib
import socket
import threading
from collections.abc import Generator


@contextlib.contextmanager
def header_within(sock: socket.socket, limit: float | None) -> Generator[None]:
    """Fail the block when it takes longer than ``limit`` seconds.

    Args:
        sock: The connection that the block reads.
        limit: Seconds for the whole block, or ``None`` for no limit.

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
        raise TimeoutError(f"the answer's header took longer than {limit:g} s")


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
