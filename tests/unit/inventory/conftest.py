"""Fixtures shared with the lifecycle tests: a test PKI and a local HTTPS server (EGRESS-004).

Dependencies:
    tests.unit.lifecycle.helpers: ``pki`` and ``https_server``.

Example:
    $ uv run pytest tests/unit/inventory/test_source_pull.py
"""

from tests.unit.lifecycle.helpers import https_server, pki

__all__ = ["https_server", "pki"]
