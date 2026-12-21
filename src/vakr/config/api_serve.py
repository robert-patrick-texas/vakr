"""Whether ``vakr-api`` can serve with the saved ``[api]`` options (16.3, CONF-009, E.49).

``vakr-api`` opens its TCP port and its socket at its start, and exits with
78 when it can't (``app.api.listeners``). ``vakr config validate`` and the
health check ``next_start`` ask the same before that start: the address is
one of this host's, the port is free or held by the running ``vakr-api``, the
service may bind a port below the host's first unprivileged port, and the
socket folder exists, or is the run folder that systemd-tmpfiles makes, the
account may make the socket in it, and the unit's ``ReadWritePaths`` hold it
(E.50). Who holds a port comes from the kernel's socket table: the owner of a
listening socket, compared with the ``vakr`` user, while systemd says that
``vakr-api`` runs. vakr's TCP listener is ``vakr-api``'s alone, so no process list is needed.

Dependencies:
    socket, ipaddress, pwd: Test binds, addresses, the service user.
    vakr.api.settings, vakr.app.api.listeners: The options and the socket probe's time.

Safety:
    Never listens and never binds over a running ``vakr-api``: a test bind is
    closed at once, before any listen, so it leaves no socket and no file. A
    socket file is only probed while ``vakr-api`` is not up. Works without
    root: the kernel's socket table can be read by every account, and the
    socket folder is judged for ``vakr`` from its owner and mode.

Example:
    >>> tcp_problems("192.0.2.1", 8080, api_up=False, may_bind_low=False)  # doctest: +SKIP
    ['api.listen_address: 192.0.2.1 is no address of this host (...)']
"""

import ipaddress
import os
import pwd
import socket
import stat
from pathlib import Path

from vakr.api.settings import ApiSettings
from vakr.app.api.listeners import STALE_PROBE_S
from vakr.config.api_sandbox import sandbox_problem
from vakr.service.user import SERVICE_USER, may_write

SOCKET_TABLES = {4: Path("/proc/net/tcp"), 6: Path("/proc/net/tcp6")}
"""The kernel's TCP socket tables by IP version, readable by every account."""
LISTEN = "0A"
"""A listening socket's state in those tables."""
FIRST_UNPRIVILEGED = Path("/proc/sys/net/ipv4/ip_unprivileged_port_start")
"""The host's first port that any account may bind (1024 unless the host says otherwise)."""
BIND_RIGHT = "cap_net_bind_service"
"""The capability that lets ``vakr-api`` bind a low port, as systemd names it."""


def serve_problems(api: ApiSettings, run_dir: Path, *, api_up: bool, may_bind_low: bool,
                   sandbox: tuple[str, str] = ("", "")) -> list[str]:  # fmt: skip
    """Say why ``vakr-api`` could not open its TCP port or its socket at its next start.

    Args:
        api: The ``[api]`` settings.
        run_dir: The run folder, which systemd-tmpfiles makes at boot.
        api_up: Whether systemd says that ``vakr-api`` runs now.
        may_bind_low: Whether its unit gives it ``CAP_NET_BIND_SERVICE``.
        sandbox: Its unit's ``ProtectSystem`` and ``ReadWritePaths`` (E.50).

    Returns:
        list[str]: One line per problem; empty when it can serve.

    Raises:
        None
    """
    found = []
    if api.listen_address:
        found += tcp_problems(api.listen_address, api.port, api_up=api_up,
                              may_bind_low=may_bind_low)  # fmt: skip
    return found + socket_problems(api.socket_path, run_dir, api_up=api_up, sandbox=sandbox)


def tcp_problems(address: str, port: int, *, api_up: bool, may_bind_low: bool) -> list[str]:
    """Say why ``vakr-api`` could not listen on ``address`` and ``port``.

    Args:
        address: ``api.listen_address``, an IP literal.
        port: ``api.port``.
        api_up: Whether ``vakr-api`` runs now; then a port that it holds is fine.
        may_bind_low: Whether its unit gives it the right to bind a low port.

    Returns:
        list[str]: One line, or none.

    Raises:
        None
    """
    if (why := bind_error(address, 0)) is not None:
        return [f"api.listen_address: {address} is no address of this host ({why.strerror})"]
    if owners := _listening_owners(address, port):
        if api_up and owners == {_service_uid()}:
            return []  # the running vakr-api holds it
        return [f"api.port: another program listens on {address} port {port}"]
    first = _first_unprivileged()
    if port < first and not may_bind_low:
        return [f"api.port: vakr-api may not bind port {port}; below {first} it needs "
                "CAP_NET_BIND_SERVICE in its unit"]  # fmt: skip
    why = bind_error(address, port)
    if why is not None and not isinstance(why, PermissionError):
        return [f"api.port: vakr-api can't bind {address} port {port} ({why.strerror})"]
    return []


def socket_problems(
    path: Path, run_dir: Path, *, api_up: bool, sandbox: tuple[str, str] = ("", "")
) -> list[str]:
    """Say why ``vakr-api`` could not make its socket at ``path``.

    Args:
        path: ``api.socket_path``.
        run_dir: The run folder, which systemd-tmpfiles makes for ``vakr`` at boot.
        api_up: Whether ``vakr-api`` runs now; then its own socket is fine.
        sandbox: Its unit's ``ProtectSystem`` and ``ReadWritePaths`` (E.50).

    Returns:
        list[str]: One line, or none.

    Raises:
        None
    """
    folder = path.parent
    if (walled := sandbox_problem(folder, *sandbox)) is not None:
        return [walled]
    try:
        info = folder.stat()
    except FileNotFoundError:
        return [] if folder == run_dir else [
            f"api.socket_path: {folder} does not exist, and nothing makes it; make it, "
            f"writable by {SERVICE_USER}"]  # fmt: skip
    except OSError as exc:
        return [f"api.socket_path: can't look at {folder} ({exc.strerror})"]
    may = may_write(info, SERVICE_USER)  # for vakr, whoever asks (E.49)
    if may is None:  # no service account on this host: judge for the caller
        may = os.access(folder, os.W_OK | os.X_OK)
    if not stat.S_ISDIR(info.st_mode) or not may:
        return [f"api.socket_path: {SERVICE_USER} can't make a socket in {folder}"]
    return _file_problems(path, api_up=api_up)


def _file_problems(path: Path, *, api_up: bool) -> list[str]:
    """Say why a file already at the socket's path would stop ``vakr-api``.

    Args:
        path: ``api.socket_path``.
        api_up: Whether ``vakr-api`` runs now; then the socket is its own.

    Returns:
        list[str]: One line, or none; a socket that nothing answers on is removed at the start.

    Raises:
        None
    """
    try:
        mode = path.lstat().st_mode
    except OSError:
        return []  # no file there: vakr-api makes it
    if not stat.S_ISSOCK(mode):
        return [f"api.socket_path: {path} exists and is not a socket"]
    if not api_up and _answers(path):
        return [f"api.socket_path: another program answers on {path}"]
    return []


def bind_error(address: str, port: int) -> OSError | None:
    """Bind a TCP socket as ``vakr-api`` would, and close it before any listen.

    Args:
        address: An IP literal.
        port: The port; 0 asks only whether the address is this host's.

    Returns:
        OSError | None: Why the bind failed, or ``None``.

    Raises:
        None
    """
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    try:
        with socket.socket(family, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if family == socket.AF_INET6:
                sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            sock.bind((address, port))
    except OSError as exc:
        return exc
    return None


def _listening_owners(address: str, port: int) -> set[int]:
    """Find the accounts that own a listening socket in the way of ``address`` and ``port``.

    Args:
        address: An IP literal; a socket on the same address or on a wildcard is in its way.
        port: The port.

    Returns:
        set[int]: Their user IDs; empty when none, or when the table can't be read.

    Raises:
        None
    """
    wanted, owners = ipaddress.ip_address(address), set()
    try:
        with SOCKET_TABLES[wanted.version].open(encoding="ascii") as table:
            next(table, None)  # the heading
            for line in table:  # the kernel's own table, read one line at a time
                fields = line.split()
                host, _, hex_port = fields[1].partition(":")
                if fields[3] != LISTEN or int(hex_port, 16) != port:
                    continue
                held = _decode(host)
                if held == wanted or held.is_unspecified or wanted.is_unspecified:
                    owners.add(int(fields[7]))
    except OSError, ValueError, IndexError:
        return owners
    return owners


def _decode(text: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    """Decode an address of the kernel's table: 32-bit words in the host's byte order.

    Args:
        text: 8 or 32 hex digits.

    Returns:
        IPv4Address | IPv6Address: The address.

    Raises:
        ValueError: If the text is no address.
    """
    raw = bytes.fromhex(text)
    words = b"".join(int.from_bytes(raw[i : i + 4], "little").to_bytes(4, "big")
                     for i in range(0, len(raw), 4))  # fmt: skip
    return ipaddress.ip_address(words)


def _service_uid() -> int | None:
    """Return the ``vakr`` user's ID, which ``vakr-api`` runs as.

    Args:
        None

    Returns:
        int | None: The ID, or ``None`` on a host without the account.

    Raises:
        None
    """
    try:
        return pwd.getpwnam(SERVICE_USER).pw_uid
    except KeyError:
        return None


def _first_unprivileged() -> int:
    """Return the host's first port that any account may bind.

    Args:
        None

    Returns:
        int: ``net.ipv4.ip_unprivileged_port_start``, else 1024.

    Raises:
        None
    """
    try:
        return int(FIRST_UNPRIVILEGED.read_text(encoding="ascii"))
    except OSError, ValueError:
        return 1024


def _answers(path: Path) -> bool:
    """Say whether a program answers on a socket file, as ``vakr-api`` asks at its start.

    Args:
        path: The socket file.

    Returns:
        bool: True when a connection is accepted.

    Raises:
        None
    """
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
        probe.settimeout(STALE_PROBE_S)
        try:
            probe.connect(str(path))
        except OSError:
            return False
    return True
