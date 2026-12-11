"""The e2e harness holds its port, and a stop while it starts leaves no server (WEB-T01 to WEB-T11).

Each Playwright worker starts its own servers with ``--port 0``
(``web/e2e/servers.ts``). ``hold_port`` binds the port the operating system
picks and keeps it bound, not listening, until ``vakr api serve`` answers on
it, so no other program takes it meanwhile. That relies on two sockets with
``SO_REUSEADDR`` binding one port while neither listens, as the API's
listener sets it (``vakr.app.api.listeners.open_tcp``). The workers stop a
server that does not start in time, so that stop must stop ``vakr api serve``.

Dependencies:
    tests.e2e.serve; vakr.app.api.listeners.

Example:
    $ uv run pytest tests/e2e/test_e2e_serve.py
"""

import signal
import socket
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.e2e import serve
from tests.e2e.serve import hold_port
from vakr.app.api.listeners import open_tcp


def test_held_port_is_free_for_the_api_listener_only() -> None:
    """WEB-T01 to WEB-T11: the API listens on the held port; another listener cannot.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    holder = hold_port(0)
    port = holder.getsockname()[1]
    try:
        # A program that binds without SO_REUSEADDR, as most do, cannot take it.
        with socket.socket() as intruder, pytest.raises(OSError, match="in use"):
            intruder.bind(("127.0.0.1", port))
        with (
            open_tcp("127.0.0.1", port) as listener,
            socket.create_connection(("127.0.0.1", port), timeout=2),
        ):
            assert listener.getsockname()[1] == port
    finally:
        holder.close()


def test_a_stop_while_the_server_starts_stops_the_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    """WEB-T01 to WEB-T11: SIGTERM, as KeyboardInterrupt, during the readiness wait.

    Args:
        tmp_path: For the fixtures file.
        monkeypatch: Stands in for the seed and the server.
        request: Kills the stand-in server if the test fails.

    Returns:
        None

    Raises:
        None
    """
    server = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    request.addfinalizer(server.kill)
    install = SimpleNamespace(
        seeded=SimpleNamespace(fixtures=lambda *_: {}), anchor=None, collector=None
    )

    def stopped(*_args: object) -> None:
        """Stand in for a stop that arrives during the wait.

        Args:
            *_args: Ignored.

        Returns:
            None

        Raises:
            KeyboardInterrupt: Always, as main's SIGTERM handler raises it.
        """
        raise KeyboardInterrupt

    monkeypatch.setattr(serve, "build_install", lambda *_: install)
    monkeypatch.setattr(serve, "start_server", lambda *_: server)
    monkeypatch.setattr(serve, "wait_ready", stopped)
    previous = signal.getsignal(signal.SIGTERM)
    out = tmp_path / "fx.json"
    try:
        with pytest.raises(KeyboardInterrupt):
            serve.main(["--port", "0", "--web-dir", str(tmp_path), "--fixtures-out", str(out)])
    finally:
        signal.signal(signal.SIGTERM, previous)
    assert server.poll() is not None
