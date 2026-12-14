"""Shared fixtures: a test PKI, a local HTTPS server, and an install with hirdir (EGRESS-004, E.43).

Dependencies:
    tests.unit.lifecycle.helpers: ``pki`` and ``https_server``.
    tests.unit.inventory.source_cli_kit: ``root``.

Example:
    $ uv run pytest tests/unit/inventory/test_source_pull.py
"""

from tests.unit.inventory.source_cli_kit import root
from tests.unit.lifecycle.helpers import https_server, pki

__all__ = ["https_server", "pki", "root"]
