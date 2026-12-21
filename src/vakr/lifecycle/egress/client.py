"""The shared outbound HTTPS client: bounded requests, streaming downloads, redirects.

Release checks and downloads, peer replication, and the exchange with an inventory source go
through this one client, so proxies, trusted CAs, timeouts and size limits are set once
(EGRESS-001). GitHub release assets redirect from ``github.com`` to a ``*.githubusercontent.com``
host, so redirects are followed, only to HTTPS URLs and a bounded number of times.

Dependencies:
    http.client: HTTP/1.1 framing (chunked bodies, headers).
    vakr.lifecycle.egress.transport: Proxy-aware, verifying connections.

Safety:
    Every connection verifies the server certificate and host name with the
    caller's context. Bodies are read with a hard byte limit; downloads are
    written to a ``.part`` file and renamed only when complete, so a partial
    file is never mistaken for a finished one. A caller that sends a token in
    ``headers`` sets ``max_redirects`` to 0.

Example:
    >>> client = HttpsClient(EgressSettings(context, ProxyPolicy(None)))  # doctest: +SKIP
    >>> client.get("https://api.github.com/").status  # doctest: +SKIP
    200
"""

import http.client
import json
import ssl
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

from vakr.lifecycle.egress.body import download_within, read_whole
from vakr.lifecycle.egress.errors import EgressError, ResponseTooLargeError, shown_url
from vakr.lifecycle.egress.header_limit import within
from vakr.lifecycle.egress.proxy import ProxyPolicy
from vakr.lifecycle.egress.transport import open_stream, tls_wrap

REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})


@dataclass(frozen=True, slots=True)
class EgressSettings:
    """Everything that shapes outbound HTTPS for one process.

    Attributes:
        context: Verifying TLS context (``truststore.build_context``).
        proxies: Proxy selection policy.
        timeout: Per-operation socket timeout in seconds.
        max_body_bytes: Limit for in-memory responses such as API JSON.
        max_redirects: Redirects followed before giving up; 0 follows none, so that a token in
            the headers stays with one host.
        user_agent: ``User-Agent`` header (GitHub requires one).
        strict_x509: Whether ``context`` enforces the strict X.509 profile.
        total_timeout: Seconds that reading one in-memory answer may take as a whole;
            ``None`` bounds each read alone.
        header_timeout: Seconds for each step that waits on the peer: a proxy's answer to
            CONNECT, the whole TLS handshake (E.49 #23), and an answer's status line and
            headers from the end of its request; ``None`` bounds each read alone.
        download_timeout: Seconds for a download's whole body (E.50); ``None``: no limit.
    """

    context: ssl.SSLContext
    proxies: ProxyPolicy = field(default_factory=lambda: ProxyPolicy(None))
    timeout: float = 30.0
    max_body_bytes: int = 4 * 1024 * 1024
    max_redirects: int = 5
    user_agent: str = "lifecycle-egress"
    strict_x509: bool = True
    total_timeout: float | None = None
    header_timeout: float | None = None
    download_timeout: float | None = None


@dataclass(frozen=True, slots=True)
class Response:
    """A complete, size-bounded HTTP response.

    Attributes:
        url: Final URL after redirects.
        status: HTTP status code.
        headers: Response headers with lower-cased names.
        body: Response body.
    """

    url: str
    status: int
    headers: Mapping[str, str]
    body: bytes

    def json(self) -> Any:
        """Decode the body as JSON.

        Args:
            None

        Returns:
            Any: The decoded document.

        Raises:
            EgressError: Step ``"http"`` when the body is not valid JSON.
        """
        try:
            return json.loads(self.body)
        except ValueError as exc:
            raise EgressError("http", f"{shown_url(self.url)}: response is not valid JSON") from exc


class _VerifiedConnection(http.client.HTTPSConnection):
    """``HTTPSConnection`` whose socket comes from the shared transport."""

    def __init__(self, host: str, port: int, settings: EgressSettings) -> None:
        """Prepare a connection; nothing is opened until the first request.

        Args:
            host: Destination host.
            port: Destination port.
            settings: Shared egress settings.

        Returns:
            None

        Raises:
            None
        """
        super().__init__(host, port, timeout=settings.timeout, context=settings.context)
        self._settings = settings

    def connect(self) -> None:
        """Open DNS, TCP, optional CONNECT tunnel, and verified TLS.

        Args:
            None

        Returns:
            None

        Raises:
            EgressError: From whichever step fails.
        """
        proxy = self._settings.proxies.proxy_for(self.host, self.port)
        s = self._settings
        raw = open_stream(self.host, self.port, proxy, s.timeout, s.header_timeout)
        self.sock = self.held = tls_wrap(raw, s.context, self.host, self.port, s.header_timeout)


class HttpsClient:
    """Bounded HTTPS requests and downloads over the shared egress settings.

    Instances hold no connection state between calls and are safe to reuse
    sequentially; they are not designed for concurrent use from threads.
    """

    def __init__(self, settings: EgressSettings) -> None:
        """Bind the client to its settings.

        Args:
            settings: Shared egress settings.

        Returns:
            None

        Raises:
            None
        """
        self.settings = settings

    def get(self, url: str, headers: Mapping[str, str] | None = None) -> Response:
        """Fetch ``url`` into memory, following redirects.

        Args:
            url: HTTPS URL.
            headers: Extra request headers.

        Returns:
            Response: Final response of any status; callers decide what a
            non-2xx status means.

        Raises:
            EgressError: On connection, TLS, redirect, or protocol failures.
            ResponseTooLargeError: When the body exceeds ``max_body_bytes``.
        """
        return self.send("GET", url, headers or {})

    def send(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None = None
    ) -> Response:
        """Send one request, and read the answer into memory.

        Args:
            method: ``GET`` or ``POST``. A redirect of a POST is never followed, so what it
                sends stays with one host.
            url: HTTPS URL.
            headers: Extra request headers.
            body: What a POST sends.

        Returns:
            Response: The answer of any status.

        Raises:
            EgressError: On connection, TLS, redirect, or protocol failures.
            ResponseTooLargeError: When the answer exceeds ``max_body_bytes``.
        """
        reply, conn, final = self._open(url, headers, method, body)
        limit = self.settings.max_body_bytes
        try:
            found = read_whole(reply, limit + 1, self.settings.total_timeout, final)
        except (OSError, http.client.HTTPException) as exc:
            raise EgressError("http", f"{shown_url(final)}: {exc}") from exc
        finally:
            conn.close()
        if len(found) > limit:
            raise ResponseTooLargeError(final, limit)
        names = {name.lower(): value for name, value in reply.getheaders()}
        return Response(final, reply.status, names, found)

    def download(
        self, url: str, dest: Path, max_bytes: int, headers: Mapping[str, str] | None = None
    ) -> int:
        """Stream ``url`` to ``dest`` without holding it in memory.

        Args:
            url: HTTPS URL; redirects are followed.
            dest: Final file path; written via ``dest.part`` then renamed.
            max_bytes: Hard size limit for the file.
            headers: Extra request headers.

        Returns:
            int: Number of bytes written.

        Raises:
            EgressError: On transport failure or a non-200 status.
            ResponseTooLargeError: When the file exceeds ``max_bytes``.
            OSError: When ``dest`` cannot be written.
        """
        reply, conn, final = self._open(url, headers or {})
        if reply.status != 200:
            conn.close()
            raise EgressError("http", f"HTTP {reply.status} from {shown_url(final)}")
        part = dest.with_name(f"{dest.name}.part")
        try:  # ``http.client`` drops ``conn.sock`` when the answer closes the connection
            written = download_within(reply, conn.held, part, max_bytes, final,
                                      self.settings.download_timeout)  # fmt: skip
        except BaseException:
            part.unlink(missing_ok=True)
            raise
        finally:
            conn.close()
        part.replace(dest)
        return written

    def _open(
        self, url: str, headers: Mapping[str, str], method: str = "GET", body: bytes | None = None
    ) -> tuple[http.client.HTTPResponse, _VerifiedConnection, str]:
        """Send a request, a GET along the redirect chain, until a final response.

        Args:
            url: Starting HTTPS URL.
            headers: Extra request headers.
            method: ``GET`` or ``POST``.
            body: What a POST sends.

        Returns:
            tuple: The unread final response, its open connection, and the
            final URL.

        Raises:
            EgressError: For non-HTTPS URLs, too many redirects, or I/O errors.
        """
        follow = self.settings.max_redirects if method == "GET" else 0
        for _ in range(follow + 1):
            parts = urlsplit(url)
            if parts.scheme != "https" or not parts.hostname:
                raise EgressError("http", f"refusing non-HTTPS URL {shown_url(url)!r}")
            conn = _VerifiedConnection(parts.hostname, parts.port or 443, self.settings)
            target = parts.path or "/"
            target += f"?{parts.query}" if parts.query else ""
            sent = {"User-Agent": self.settings.user_agent, **headers}
            try:
                conn.request(method, target, body, sent)
                with within(conn.sock, self.settings.header_timeout):
                    reply = conn.getresponse()
            except (OSError, http.client.HTTPException) as exc:
                conn.close()
                raise EgressError("http", f"{method} {shown_url(url)}: {exc}") from exc
            except ValueError:  # its text would show the header, which may hold a token
                conn.close()
                raise EgressError("http", "the address or a header has a character that HTTP "
                                          "doesn't allow") from None  # fmt: skip
            location = reply.getheader("Location")
            if reply.status not in REDIRECT_STATUSES or not location:
                return reply, conn, url
            conn.close()
            if not follow:
                raise EgressError("http", f"HTTP {reply.status}: the server names another address, "
                                          "and vakr doesn't follow it")  # fmt: skip
            url = urljoin(url, location)
        raise EgressError("http", f"too many redirects (>{self.settings.max_redirects})")
