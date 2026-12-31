"""Serve a seeded scenario in-process, for the tests of the seeds (WEB-T01 to WEB-T07, E.60, E.82).

Dependencies:
    tests.e2e.seed; vakr.app.api.build; tests.unit.api.api_testkit.peer_client.

Safety:
    Passwords are made for each install and never printed.

Example:
    >>> serving.__name__
    'serving'
"""

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from tests.e2e.seed import ADMIN_USER, OPERATOR_USER, Install, build_install
from tests.unit.api.api_testkit import peer_client
from tests.unit.auth.auth_testkit import cheap_hasher, new_password
from vakr.api.app import create_app
from vakr.app.api.build import build_parts
from vakr.auth import Passwords
from vakr.domain.users import Role


@contextmanager
def serving(
    root: Path, scenario: str, role: Role = Role.OPERATOR
) -> Generator[tuple[Install, Any]]:
    """Seed one install as ``tests.e2e.serve`` does, and serve it to a caller on the socket.

    Args:
        root: An empty directory.
        scenario: One of ``tests.e2e.seed.SCENARIOS``.
        role: The caller's role.

    Returns:
        Generator[tuple[Install, Any]]: The install and a test client.

    Raises:
        None
    """
    passwords = {ADMIN_USER: new_password(), OPERATOR_USER: new_password()}
    hashing = Passwords(cheap_hasher())
    install = build_install(root, 18999, scenario, passwords, hashing)
    parts = build_parts(install.paths, passwords=hashing)
    try:
        yield install, peer_client(create_app(parts.context), role)
    finally:
        parts.close()
        if install.collector is not None:
            install.collector.close()
