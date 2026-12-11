# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Read testrun's settings from ``[tool.testrun]`` and pytest's own table.

testrun is portable (blueprint section 29): its project values live in the
project's ``pyproject.toml``. ``[tool.testrun]`` holds the base ref, the
mapping patterns, and the load thresholds; the test folders come from
``testpaths`` in ``[tool.pytest.ini_options]``, so they are never written
twice. An unknown key is an error, so a misspelt
threshold cannot silently fall back to a default.

Dependencies:
    tomllib: Standard-library TOML parser.
    testrun_load, testrun_select: The ``Limits`` and ``Rules`` it fills.

Safety:
    Read-only.

Example:
    >>> load_config(Path("pyproject.toml")).limits.max_wait
    600.0
"""

import tomllib
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from testrun_load import Limits
from testrun_select import Rules

_LISTS = ("sources", "tool-folders", "documents", "always")
_NUMBERS = (
    *("min-workers", "max-workers", "memory-per-worker-mib"),
    *("sample-seconds", "poll-seconds", "max-wait-seconds", "small-host-cpus"),
)
KEYS = frozenset({"base", "dist", *_LISTS, *_NUMBERS})


class ConfigError(Exception):
    """The configuration file is missing, malformed, or has an unknown key."""


@dataclass(frozen=True)
class Config:
    """Everything testrun reads from the project. Immutable.

    Attributes:
        limits: Load thresholds and the bound on the wait.
        rules: Changed-area mapping values.
        dist: pytest-xdist's ``--dist`` mode.
    """

    limits: Limits
    rules: Rules
    dist: str

    def with_base(self, base: str) -> Config:
        """Return a copy that compares with another git ref.

        Args:
            base: The ref, such as ``HEAD`` for uncommitted changes only.

        Returns:
            Config: The copy.

        Raises:
            None
        """
        return replace(self, rules=replace(self.rules, base=base))


def _strings(table: dict[str, Any], key: str, where: str) -> tuple[str, ...]:
    """Read an optional list of strings.

    Args:
        table: The TOML table.
        key: The key.
        where: The table's name, for errors.

    Returns:
        tuple[str, ...]: The strings; empty when the key is absent.

    Raises:
        ConfigError: If the value is not a list of strings.
    """
    value = table.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ConfigError(f"[{where}] {key} must be a list of strings")
    return tuple(value)


def _number(table: dict[str, Any], key: str, default: float, whole: bool = False) -> float:
    """Read an optional positive number.

    Args:
        table: ``[tool.testrun]``.
        key: The key.
        default: The value when the key is absent.
        whole: True when only whole numbers are allowed.

    Returns:
        float: The value.

    Raises:
        ConfigError: If the value is not a positive number, or not whole when it must be.
    """
    value = table.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int | float) or value <= 0:
        raise ConfigError(f"[tool.testrun] {key} must be a positive number")
    if whole and value != int(value):
        raise ConfigError(f"[tool.testrun] {key} must be a whole number")
    return value


def _limits(table: dict[str, Any]) -> Limits:
    """Build the load thresholds, keeping the defaults for absent keys.

    Args:
        table: ``[tool.testrun]``.

    Returns:
        Limits: The thresholds.

    Raises:
        ConfigError: If a value is invalid, or the minimum exceeds the maximum.
    """
    base = Limits()
    mib = _number(table, "memory-per-worker-mib", base.memory_per_worker / 2**20, whole=True)
    limits = Limits(
        min_workers=int(_number(table, "min-workers", base.min_workers, whole=True)),
        max_workers=int(_number(table, "max-workers", base.max_workers, whole=True)),
        memory_per_worker=int(mib) * 2**20,
        sample=_number(table, "sample-seconds", base.sample),
        poll=_number(table, "poll-seconds", base.poll),
        max_wait=_number(table, "max-wait-seconds", base.max_wait),
        small_host_cpus=int(_number(table, "small-host-cpus", base.small_host_cpus, whole=True)),
    )
    if limits.min_workers > limits.max_workers:
        raise ConfigError("[tool.testrun] min-workers must not exceed max-workers")
    return limits


def load_config(path: Path) -> Config:
    """Read and check ``[tool.testrun]`` and ``[tool.pytest.ini_options]``.

    Args:
        path: The ``pyproject.toml`` file.

    Returns:
        Config: The settings.

    Raises:
        ConfigError: If the file cannot be read or a value is invalid.
    """
    try:
        tool = tomllib.loads(path.read_text(encoding="utf-8")).get("tool", {})
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"{path}: {exc}") from exc
    table, pytest = tool.get("testrun", {}), tool.get("pytest", {}).get("ini_options", {})
    if unknown := sorted(set(table) - KEYS):
        raise ConfigError(f"{path}: unknown [tool.testrun] keys: {', '.join(unknown)}")
    rules = Rules(
        base=str(table.get("base", "origin/main")),
        trees=_strings(table, "sources", "tool.testrun")
        + _strings(pytest, "testpaths", "tool.pytest.ini_options"),
        tools=_strings(table, "tool-folders", "tool.testrun"),
        documents=_strings(table, "documents", "tool.testrun"),
        always=_strings(table, "always", "tool.testrun"),
    )
    return Config(_limits(table), rules, str(table.get("dist", "load")))
