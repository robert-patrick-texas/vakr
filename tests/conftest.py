"""Test-wide fixtures: host ping permission, timing tests, and ports for test servers.

A host that cannot ping makes the ``icmp`` health check CRITICAL (ICMP-012,
a hard stop). CI runners often cannot ping, so tests that judge overall
health (``vakr doctor``, ``vakr check health``) would fail there for a
reason unrelated to what they test. On such a host, and only there, the
registered ``icmp`` check is replaced by a neutral one. The ICMP check's own
tests call it directly and still exercise it on every host.

A test that times the event loop or a deadline asks for ``frozen_heap``,
and a test that starts a server on a TCP port asks for ``loopback_port``
(Appendix E.50).

Dependencies:
    pytest, gc; the ICMP socket probes and the health registry; tests.e2e.serve's port holder.

Example:
    $ uv run pytest tests/unit/test_cli.py
"""

import gc
from collections.abc import Iterator

import pytest

from vakr.adapters.icmp.health import raw_socket_problem, socket_problem
from vakr.health import registry
from vakr.health.model import CheckResult, Status

HOST_CANNOT_PING = socket_problem() is not None and raw_socket_problem() is not None


def check_icmp() -> CheckResult:
    """Stand in for the ICMP check on a test host that cannot ping.

    Args:
        None

    Returns:
        CheckResult: OK, saying the real check was skipped.

    Raises:
        None
    """
    return CheckResult("icmp", Status.OK, "not checked: this test host cannot ping")


@pytest.fixture(autouse=True)
def _neutral_icmp_health(monkeypatch: pytest.MonkeyPatch) -> None:
    """Replace the registered ICMP check on hosts that cannot ping.

    Args:
        monkeypatch: Swaps the registry entry.

    Returns:
        None

    Raises:
        None
    """
    if HOST_CANNOT_PING:
        real = registry.check_icmp
        checks = tuple(check_icmp if c is real else c for c in registry.CHECKS)
        monkeypatch.setattr(registry, "CHECKS", checks)


@pytest.fixture
def frozen_heap() -> Iterator[None]:
    """Keep the objects that earlier tests left out of this test's garbage collections.

    A worker of the full suite holds about 600,000 objects from earlier tests.
    A full collection over them stops the process for 0.2 to 0.5 s, and a test
    that times the event loop or a deadline then fails for a cause outside the
    code under test (E.50 #18). Frozen objects are not scanned; the objects the
    test makes still are.

    Args:
        None

    Returns:
        Iterator[None]: Yields once; the heap is unfrozen after the test.

    Raises:
        None
    """
    gc.freeze()
    yield
    gc.unfreeze()


@pytest.fixture
def loopback_port() -> Iterator[int]:
    """Hold a free TCP port on 127.0.0.1 for a server that the test starts.

    A port that is probed and let go can be taken by another worker before the
    server binds it. The web tests' ``hold_port`` binds it with ``SO_REUSEADDR``
    and never listens, so on Linux no bind to port 0 and no connect gets the
    port, while ``vakr-api``, which sets ``SO_REUSEADDR`` too, binds and listens
    on it (E.50 #19).

    Args:
        None

    Returns:
        Iterator[int]: Yields the port; the holder closes after the test.

    Raises:
        OSError: If no port can be bound.
    """
    from tests.e2e.serve import hold_port  # only the tests that ask for a port load it

    with hold_port(0) as holder:
        yield holder.getsockname()[1]
