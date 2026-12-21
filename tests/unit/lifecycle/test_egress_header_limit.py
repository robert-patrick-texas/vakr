"""EGRESS-001, E.48, E.49: a header and a TLS handshake must each end within their time limit.

A local HTTPS server, and a local CONNECT proxy, send their header one byte
every ``GAP`` seconds. With a header limit of ``LIMIT`` seconds, the shared
client fails soon after the limit, with a message that names the host and
the limit, instead of waiting for the whole header. A header that comes at
once passes, also when the body after it comes slowly: the body has limits
of its own. A server that sends its part of the TLS handshake a byte at a
time fails the same way (E.49), also in the diagnosis's two extra handshakes.
The limit is a parameter, so the test takes a fraction of a second.

Dependencies:
    tests.unit.lifecycle.helpers: The test certificates.

Example:
    $ uv run pytest tests/unit/lifecycle/test_egress_header_limit.py
"""

import http.client
import socket
import ssl
import threading
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest

from tests.unit.lifecycle.helpers import Pki
from vakr.api.settings import ANSWER_LIMIT_S, DOWNLOAD_LIMIT_S, HEADER_LIMIT_S
from vakr.cli import cmd_tls
from vakr.config.loader import EffectiveConfig
from vakr.lifecycle.egress.body import read_whole, stream_to
from vakr.lifecycle.egress.client import EgressSettings, HttpsClient, Response
from vakr.lifecycle.egress.diagnose import diagnose
from vakr.lifecycle.egress.errors import EgressError, ResponseTooLargeError
from vakr.lifecycle.egress.header_limit import within
from vakr.lifecycle.egress.peek import peek_presented_certificate
from vakr.lifecycle.egress.proxy import ProxyPolicy, parse_proxy_url
from vakr.lifecycle.egress.strict import confirm_relaxed
from vakr.paths import InstallPaths

LIMIT = 0.5
GAP = 0.1
"""The header limit of the test, and the time between two bytes of a slow header."""
HEAD = b"HTTP/1.1 200 OK\r\nContent-Length: 9\r\nX-Note: made-up padding\r\n\r\n"
BODY = b"slow-body"
"""At ``GAP``, the header alone takes 6 s: far beyond the limit."""
CONNECTED = b"HTTP/1.1 200 Connection established\r\n\r\n"
CLOSING = b"HTTP/1.1 200 OK\r\nContent-Length: 9\r\nConnection: close\r\n\r\n"
OLD = b"HTTP/1.0 200 OK\r\nContent-Length: 9\r\n\r\n"
"""Answers after which ``http.client`` lets go of the connection's socket."""


def _read_head(sock: socket.socket) -> bytes:
    """Read a request up to its blank line.

    Args:
        sock: The connection.

    Returns:
        bytes: What came, empty when the peer closed first.

    Raises:
        OSError: When the connection fails.
    """
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = sock.recv(1024)
        if not chunk:
            return b""
        data += chunk
    return data


def _send(sock: socket.socket, data: bytes, gap: float) -> None:
    """Send ``data``, one byte every ``gap`` seconds, or at once when ``gap`` is 0.

    Args:
        sock: The connection.
        data: What to send.
        gap: Seconds between two bytes.

    Returns:
        None

    Raises:
        OSError: When the peer closed the connection.
    """
    if not gap:
        sock.sendall(data)
        return
    for byte in data:
        sock.sendall(bytes([byte]))
        time.sleep(gap)


@contextmanager
def _serving(handle: Callable[[socket.socket], None]) -> Generator[int]:
    """Run ``handle`` for each connection to a local port, in a thread.

    Args:
        handle: Serves one accepted connection; closed afterwards.

    Returns:
        Generator[int]: The port; the server stops on exit.

    Raises:
        None
    """
    listener = socket.create_server(("127.0.0.1", 0))
    listener.settimeout(0.05)
    done = threading.Event()

    def serve() -> None:
        """Accept until the test ends.

        Args:
            None

        Returns:
            None

        Raises:
            None
        """
        while not done.is_set():
            try:
                conn, _ = listener.accept()
            except TimeoutError:
                continue
            conn.settimeout(10)
            try:
                with conn:
                    handle(conn)
            except OSError:  # the client gave up, as it should
                pass

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        yield listener.getsockname()[1]
    finally:
        done.set()
        thread.join(10)
        listener.close()


def _tls_answer(
    pki: Pki, head_gap: float, body_gap: float, head: bytes = HEAD
) -> Callable[[socket.socket], None]:
    """Make a TLS server's handler that answers each request with ``head`` and ``BODY``.

    Args:
        pki: The test certificates.
        head_gap: Seconds between two bytes of the header.
        body_gap: Seconds between two bytes of the body.
        head: The status line and headers.

    Returns:
        Callable: The handler.

    Raises:
        None
    """
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(pki.server.cert_path, pki.server.key_path)

    def handle(conn: socket.socket) -> None:
        """Answer one request.

        Args:
            conn: The accepted connection.

        Returns:
            None

        Raises:
            OSError: When the client closed the connection.
        """
        with context.wrap_socket(conn, server_side=True) as tls:
            if _read_head(tls):
                _send(tls, head, head_gap)
                _send(tls, BODY, body_gap)

    return handle


def _slow_proxy(conn: socket.socket) -> None:
    """Answer a CONNECT one byte at a time, as a stuck proxy might.

    Args:
        conn: The accepted connection.

    Returns:
        None

    Raises:
        OSError: When the client closed the connection.
    """
    if _read_head(conn):
        _send(conn, CONNECTED, GAP)


def _slow_handshake(conn: socket.socket) -> None:
    """Take the ClientHello, then send a TLS record's start one byte at a time.

    Args:
        conn: The accepted connection.

    Returns:
        None

    Raises:
        OSError: When the client closed the connection.
    """
    if conn.recv(4096):
        _send(conn, b"\x16\x03\x03\x40\x00" + b"\x02" * 60, GAP)  # 6.5 s at GAP


def _settings(pki: Pki, proxy: str | None = None) -> EgressSettings:
    """Egress settings that trust the test CA, with the test's header limit.

    Args:
        pki: The test certificates.
        proxy: A proxy URL, or ``None``.

    Returns:
        EgressSettings: The settings.

    Raises:
        None
    """
    context = ssl.create_default_context(cafile=str(pki.ca.cert_path))
    policy = ProxyPolicy(parse_proxy_url(proxy) if proxy else None)
    return EgressSettings(context, policy, timeout=10.0, header_timeout=LIMIT)


def test_egress_001_a_header_a_byte_at_a_time_fails_soon_after_the_limit(pki: Pki) -> None:
    """EGRESS-001, E.48: the call, and the diagnosis's status line, end soon after the limit.

    Args:
        pki: The test certificates.

    Returns:
        None

    Raises:
        None
    """
    with _serving(_tls_answer(pki, GAP, 0)) as port:
        url = f"https://127.0.0.1:{port}/bundle"
        started = time.monotonic()
        with pytest.raises(EgressError) as failed:
            HttpsClient(_settings(pki)).get(f"{url}?sig=made-up-signature")
        took = time.monotonic() - started
        steps = diagnose(url, _settings(pki)).steps
    assert failed.value.step == "http"
    assert f"{url}: the answer's header took longer than {LIMIT:g} s" in str(failed.value)
    assert "made-up-signature" not in str(failed.value)  # a query may hold a token
    assert LIMIT <= took < LIMIT + 3  # the whole header would take 6 s
    assert (steps[-1].name, steps[-1].ok) == ("http", False)
    assert f"took longer than {LIMIT:g} s" in steps[-1].detail


def test_egress_001_a_prompt_header_passes_and_a_slow_body_is_not_its_business(
    pki: Pki,
) -> None:
    """EGRESS-001, E.48: a header at once passes; a body slower than the header limit too.

    Args:
        pki: The test certificates.

    Returns:
        None

    Raises:
        None
    """
    with _serving(_tls_answer(pki, 0, GAP)) as port:
        started = time.monotonic()
        answer = HttpsClient(_settings(pki)).get(f"https://127.0.0.1:{port}/")
        took = time.monotonic() - started
    assert (answer.status, answer.body) == (200, BODY)
    assert took > LIMIT  # the body alone took 0.9 s


def test_egress_001_a_proxy_that_answers_connect_a_byte_at_a_time(pki: Pki) -> None:
    """EGRESS-001, E.48: a proxy's answer to CONNECT has the same limit, at the proxy step.

    Args:
        pki: The test certificates.

    Returns:
        None

    Raises:
        None
    """
    with _serving(_slow_proxy) as port:
        settings = _settings(pki, f"http://127.0.0.1:{port}")
        started = time.monotonic()
        with pytest.raises(EgressError) as failed:
            HttpsClient(settings).get("https://hirdir.example.net/bundle")
        took = time.monotonic() - started
        steps = diagnose("https://hirdir.example.net/bundle", settings).steps
    assert failed.value.step == "proxy"
    assert "CONNECT hirdir.example.net:443 failed" in str(failed.value)
    assert f"the answer's header took longer than {LIMIT:g} s" in str(failed.value)
    assert LIMIT <= took < LIMIT + 3  # the whole answer would take 4 s
    assert (steps[-1].name, steps[-1].ok) == ("proxy", False)


def test_egress_001_a_handshake_a_byte_at_a_time_fails_soon_after_the_limit(pki: Pki) -> None:
    """E.49: the TLS handshake as a whole has the limit: the call, the diagnosis, the peek.

    Args:
        pki: The test certificates.

    Returns:
        None

    Raises:
        None
    """
    with _serving(_slow_handshake) as port:
        started = time.monotonic()
        with pytest.raises(EgressError) as failed:
            HttpsClient(_settings(pki)).get(f"https://127.0.0.1:{port}/bundle")
        took = time.monotonic() - started
        steps = diagnose(f"https://127.0.0.1:{port}/", _settings(pki)).steps
        started = time.monotonic()
        with pytest.raises(EgressError) as peeked:
            peek_presented_certificate("127.0.0.1", port, None, 10.0, LIMIT)
        with pytest.raises(EgressError) as confirmed:
            confirm_relaxed("127.0.0.1", port, None, 10.0, _settings(pki).context, LIMIT)
        both = time.monotonic() - started
    message = f"handshake with 127.0.0.1:{port} failed: the TLS handshake took longer than"
    assert failed.value.step == "tls"
    assert f"{message} {LIMIT:g} s" in str(failed.value)
    assert LIMIT <= took < LIMIT + 3  # the whole record would take 6.5 s
    assert (steps[-1].name, steps[-1].ok) == ("tls", False)
    assert f"took longer than {LIMIT:g} s" in steps[-1].detail
    assert message in str(peeked.value)
    assert message in str(confirmed.value)
    assert both < 2 * LIMIT + 3


def test_egress_001_the_peek_through_a_slow_proxy_has_the_limit() -> None:
    """E.49: the diagnosis's extra handshakes go through a proxy's CONNECT with the limit too.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    with _serving(_slow_proxy) as port:
        proxy = parse_proxy_url(f"http://127.0.0.1:{port}")
        started = time.monotonic()
        with pytest.raises(EgressError) as failed:
            peek_presented_certificate("hirdir.example.net", 443, proxy, 10.0, LIMIT)
        took = time.monotonic() - started
    assert failed.value.step == "proxy"
    assert f"took longer than {LIMIT:g} s" in str(failed.value)
    assert LIMIT <= took < LIMIT + 3


def test_egress_001_a_failure_of_its_own_stays_itself() -> None:
    """EGRESS-001, E.48: a read that fails before the limit keeps its own error, at once.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    left, right = socket.socketpair()
    started = time.monotonic()
    with left, right, pytest.raises(ConnectionResetError), within(left, 5.0):
        raise ConnectionResetError("reset by the server")
    assert time.monotonic() - started < 1  # the timer stopped with the block


def test_egress_001_vakr_sets_the_limit_of_e48(
    tmp_path: Path, pki: Pki, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.48: vakr's own settings carry the header limit, 10 s, and the whole answer's, 60 s.

    Args:
        tmp_path: Temporary directory, vakr's root.
        pki: The test certificates.
        monkeypatch: Pytest monkeypatch.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setenv("VAKR_ROOT", str(tmp_path / "root"))
    monkeypatch.setattr(cmd_tls, "OS_BUNDLES", (pki.other_ca.cert_path,))
    settings = cmd_tls.build_egress_settings(InstallPaths.from_environment(),
                                             EffectiveConfig({}), {})  # fmt: skip
    assert settings.header_timeout == HEADER_LIMIT_S == 10.0  # the handshake's too (E.49 #23)
    assert settings.total_timeout == ANSWER_LIMIT_S == 60.0  # the update check, replication
    assert settings.download_timeout == DOWNLOAD_LIMIT_S == 1800.0  # a release package (E.50)


@pytest.mark.parametrize("head", [HEAD, CLOSING, OLD], ids=["kept-open", "close", "http-1.0"])
def test_egress_001_a_download_that_trickles_fails_soon_after_its_limit(
    tmp_path: Path, pki: Pki, head: bytes
) -> None:
    """EGRESS-001, E.50 #9: a whole download has a limit; the message names the host and it.

    With ``Connection: close`` or HTTP/1.0, ``http.client`` drops the connection's
    socket when the answer begins: the limit still cuts the download.

    Args:
        tmp_path: Directory for the download.
        pki: The test certificates.
        head: The answer's status line and headers.

    Returns:
        None

    Raises:
        None
    """
    dest = tmp_path / "vakr.deb"
    with _serving(_tls_answer(pki, 0, 5 * GAP, head)) as port:
        url = f"https://127.0.0.1:{port}/vakr.deb"
        client = HttpsClient(replace(_settings(pki), download_timeout=LIMIT))
        started = time.monotonic()
        with pytest.raises(EgressError) as failed:
            client.download(f"{url}?sig=made-up-signature", dest, 100)
        took = time.monotonic() - started
    with _serving(_tls_answer(pki, 0, GAP, head)) as port:
        quick = HttpsClient(replace(_settings(pki), download_timeout=5.0))
        whole = quick.download(f"https://127.0.0.1:{port}/vakr.deb", dest, 100)
    assert f"{url}: the download took longer than {LIMIT:g} s" in str(failed.value)
    assert "made-up-signature" not in str(failed.value)
    assert LIMIT <= took < LIMIT + 3  # the whole body would take 4.5 s
    assert whole == len(BODY)  # within its limit, it passes
    assert dest.read_bytes() == BODY
    assert not (tmp_path / "vakr.deb.part").exists()


class _Broken:
    """An answer whose body comes one byte at each read, or breaks."""

    def read(self, _most: int) -> bytes:
        """Fail as a dropped connection does.

        Args:
            _most: Bytes asked for.

        Returns:
            bytes: Never.

        Raises:
            OSError: Always.
        """
        raise OSError("reset by the server")

    def read1(self, _most: int) -> bytes:
        """Give one byte.

        Args:
            _most: Bytes asked for.

        Returns:
            bytes: One byte.

        Raises:
            None
        """
        return b"x"


def test_egress_001_no_message_shows_a_query_or_a_user(tmp_path: Path) -> None:
    """E.48 #2: a signed redirect's query never shows in an error, nor a user part.

    Args:
        tmp_path: Directory for a download's part file.

    Returns:
        None

    Raises:
        None
    """
    url = "https://made-up-user@assets.example.net:8443/pkg?sig=made-up&jwt=made-up"
    reply = cast(http.client.HTTPResponse, _Broken())
    messages = [str(ResponseTooLargeError(url, 4))]
    for fails in (lambda: stream_to(reply, tmp_path / "pkg.part", 10, url),
                  lambda: read_whole(reply, 10, -1.0, url),  # a limit already passed
                  lambda: Response(url, 200, {}, b"{").json(),
                  lambda: HttpsClient(EgressSettings(ssl.create_default_context())).get(
                      url.replace("https:", "http:"))):  # fmt: skip
        with pytest.raises(EgressError) as failed:
            fails()
        messages.append(str(failed.value))
    for message in messages:
        assert "assets.example.net:8443/pkg" in message
        assert "made-up" not in message
