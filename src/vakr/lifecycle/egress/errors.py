"""Exceptions for outbound HTTPS, each tied to the step that failed.

An operator debugging egress through a firewall and an inspecting proxy needs
to know *where* a connection broke: name resolution, the TCP connect, the
proxy's CONNECT reply, the TLS handshake, or the HTTP exchange. Every error
raised by this package carries that step name so callers can print it and
run the step-by-step diagnosis (EGRESS-005) when appropriate.

Dependencies:
    None.

Safety:
    Messages contain host names, ports, and status codes only. Proxy URLs
    never carry credentials (``proxy`` rejects them), so messages are safe to
    log and paste into tickets.

Example:
    >>> str(EgressError("dns", "api.github.com: name not known"))
    'dns: api.github.com: name not known'
    >>> shown_url("https://u@[2001:db8::1]:8443/x?sig=made-up")
    'https://[2001:db8::1]:8443/x'
"""

from urllib.parse import urlsplit, urlunsplit


def shown_url(url: str) -> str:
    """Return an address for a message: scheme, host, port and path, no user part, no query.

    A query, such as a signed redirect's, may hold a token, so no message shows it.

    Args:
        url: The address.

    Returns:
        str: The address without its user part, query and fragment.

    Raises:
        None
    """
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc.rpartition("@")[2], parts.path, "", ""))


class EgressError(Exception):
    """Outbound HTTPS failed at a named step.

    Attributes:
        step: One of ``"config"``, ``"dns"``, ``"tcp"``, ``"proxy"``,
            ``"tls"``, or ``"http"``.
    """

    def __init__(self, step: str, message: str) -> None:
        """Record the failing step with an operator-readable message.

        Args:
            step: Name of the step that failed.
            message: What went wrong, without secrets.

        Returns:
            None

        Raises:
            None
        """
        super().__init__(f"{step}: {message}")
        self.step = step


class CertificateVerifyError(EgressError):
    """The server's certificate chain or host name failed verification.

    Attributes:
        host: Host name the client expected the certificate to match.
        port: TCP port of the TLS server.
        reason: OpenSSL's verification message, for example
            ``"unable to get local issuer certificate"``.
        code: OpenSSL's ``X509_V_ERR_*`` number, or ``None`` when unknown.
    """

    def __init__(self, host: str, port: int, reason: str, code: int | None = None) -> None:
        """Describe a verification failure for ``host:port``.

        Args:
            host: Expected server name.
            port: Server port.
            reason: Verification failure reason from OpenSSL.
            code: OpenSSL verify error number, which identifies strict-profile
                failures (EGRESS-005).

        Returns:
            None

        Raises:
            None
        """
        super().__init__("tls", f"certificate verify failed for {host}:{port}: {reason}")
        self.host = host
        self.port = port
        self.reason = reason
        self.code = code


class ResponseTooLargeError(EgressError):
    """A response body or download exceeded its configured size bound."""

    def __init__(self, url: str, limit: int) -> None:
        """Describe the oversize response.

        Args:
            url: URL whose body was too large.
            limit: Maximum permitted size in bytes.

        Returns:
            None

        Raises:
            None
        """
        super().__init__("http", f"{shown_url(url)}: response exceeds {limit} bytes")
        self.limit = limit
