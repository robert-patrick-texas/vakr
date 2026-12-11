"""The end-to-end harness holds the port it picks until the API listens on it (WEB-T01 to WEB-T11).

Each Playwright worker starts its own servers with ``--port 0``
(``web/e2e/servers.ts``). ``hold_port`` binds the port the operating system
picks and keeps it bound, not listening, until ``vakr api serve`` answers on
it, so no other program takes it meanwhile. That relies on two sockets with
``SO_REUSEADDR`` binding one port while neither listens, as the API's
listener sets it (``vakr.app.api.listeners.open_tcp``).

Dependencies:
    tests.e2e.serve; vakr.app.api.listeners.

Example:
    $ uv run pytest tests/e2e/test_e2e_serve.py
"""

import socket

import pytest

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
