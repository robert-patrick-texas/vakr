# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Read typed values from the release tool's parsed configuration (``release.toml``).

A typo in a release config should stop a release, not silently sign the
wrong files, so every key is read through one of these helpers, which name
the key and the type it needs. The configuration's tables share them.

Dependencies:
    pathlib: Configured paths, resolved against the repository root.

Safety:
    Read-only.

Example:
    >>> string_list({"artifacts": ["dist/x.deb"]}, "artifacts")
    ('dist/x.deb',)
"""

from collections.abc import Mapping
from pathlib import Path
from typing import Any


class ConfigError(ValueError):
    """The release configuration is missing, malformed, or inconsistent."""


def resolve(root: Path, value: str) -> Path:
    """Resolve a configured path against the repository root.

    Args:
        root: Repository root.
        value: Path from the config; ``~`` expands to the user's home.

    Returns:
        Path: ``value`` itself when absolute after expansion, else under ``root``.

    Raises:
        None
    """
    # Joining an absolute path discards root, which is what an absolute or
    # home-relative key path (the signing key) needs.
    return root / Path(value).expanduser()


def string_value(data: Mapping[str, Any], key: str) -> str:
    """Return a required, non-empty string value.

    Args:
        data: Parsed configuration table.
        key: Key to read.

    Returns:
        str: The value.

    Raises:
        ConfigError: If the key is missing, empty, or not a string.
    """
    value = data.get(key)
    if not isinstance(value, str) or not value:
        raise ConfigError(f"{key} must be a non-empty string")
    return value


def string_list(data: Mapping[str, Any], key: str) -> tuple[str, ...]:
    """Return a required list of non-empty strings.

    Args:
        data: Parsed configuration table.
        key: Key to read.

    Returns:
        tuple[str, ...]: The values, in order.

    Raises:
        ConfigError: If the key is missing or holds anything but strings.
    """
    value = data.get(key)
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise ConfigError(f"{key} must be a list of non-empty strings")
    return tuple(value)
