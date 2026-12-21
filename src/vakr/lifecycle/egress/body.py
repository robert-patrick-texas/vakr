"""Read the body of an HTTPS answer, into memory or into a file, within its bounds (EGRESS-001).

Dependencies:
    http.client: The unread answer.

Safety:
    Never more than the given number of bytes is read. A time limit for the whole
    answer, or the whole download, stops a server that sends a little at a time,
    which no limit for one read can do.

Example:
    >>> read_whole(reply, 1_000_001, 300.0, "https://hirdir.example.net/")  # doctest: +SKIP
"""

import http.client
import socket
import time
from pathlib import Path

from vakr.lifecycle.egress.errors import EgressError, ResponseTooLargeError, shown_url
from vakr.lifecycle.egress.header_limit import within

CHUNK_BYTES = 64 * 1024


def read_whole(
    reply: http.client.HTTPResponse, most: int, total_timeout: float | None, url: str
) -> bytes:
    """Read a response body into memory, within a time limit for the whole of it.

    Args:
        reply: Unread response.
        most: Most bytes read.
        total_timeout: Seconds for the whole body, or ``None``.
        url: Final URL, for the error message.

    Returns:
        bytes: The body, cut at ``most``.

    Raises:
        EgressError: When the limit passes before the end.
        OSError: When a read fails.
    """
    if total_timeout is None:
        return reply.read(most)
    ends, parts, size = time.monotonic() + total_timeout, [], 0
    while size < most and (chunk := reply.read1(min(CHUNK_BYTES, most - size))):
        parts.append(chunk)
        size += len(chunk)
        if time.monotonic() > ends:
            raise EgressError("http", f"{shown_url(url)}: the answer took longer than "
                                      f"{total_timeout:g} s")  # fmt: skip
    return b"".join(parts)


def download_within(
    reply: http.client.HTTPResponse,
    sock: socket.socket,
    part: Path,
    max_bytes: int,
    url: str,
    limit: float | None,
) -> int:
    """Copy a response body to ``part`` within a time limit for the whole download.

    Args:
        reply: Unread response.
        sock: The connection that ``reply`` reads.
        part: Temporary destination file.
        max_bytes: Hard size limit.
        url: URL for error messages.
        limit: Seconds for the whole body, or ``None`` for no limit.

    Returns:
        int: Bytes written.

    Raises:
        ResponseTooLargeError: When the body exceeds ``max_bytes``.
        EgressError: When the connection fails mid-body, or the limit passes first.
    """
    try:
        with within(sock, limit, "the download"):
            return stream_to(reply, part, max_bytes, url)
    except TimeoutError as exc:
        raise EgressError("http", f"{shown_url(url)}: {exc}") from None


def stream_to(reply: http.client.HTTPResponse, part: Path, max_bytes: int, url: str) -> int:
    """Copy a response body to ``part`` in chunks, enforcing ``max_bytes``.

    Args:
        reply: Unread response.
        part: Temporary destination file.
        max_bytes: Hard size limit.
        url: URL for error messages.

    Returns:
        int: Bytes written.

    Raises:
        ResponseTooLargeError: When the body exceeds ``max_bytes``.
        EgressError: When the connection fails mid-body.
    """
    written = 0
    with part.open("wb") as out:
        while True:
            try:
                chunk = reply.read(CHUNK_BYTES)
            except (OSError, http.client.HTTPException) as exc:
                raise EgressError("http", f"{shown_url(url)}: download interrupted: {exc}") from exc
            if not chunk:
                return written
            written += len(chunk)
            if written > max_bytes:
                raise ResponseTooLargeError(url, max_bytes)
            out.write(chunk)
