# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Read and check ``longtests.toml``: the long tests, their sizes and the map of areas.

An unknown key, test or size is an error. A typo in the map must stop the tool, and
never drop a path from a test without a word.

Dependencies:
    tomllib: Standard-library TOML parser.
    longtests_model: The values that this module fills.

Safety:
    Read-only.

Example:
    >>> load_config(Path("tools/longtests/longtests.toml")).size
    'release'
"""

import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from longtests_model import Area, Config, Need, Packages, Test, patterns

EVERY = "every"
"""In an area's ``tests``: every long test."""
PACKAGES = "[packages]"
"""The one area with no paths: it is for the lock file and the project file."""


class ConfigError(Exception):
    """The configuration file is missing, malformed, or names something unknown."""


def _known(table: Mapping[str, Any], keys: set[str], where: str) -> None:
    """Refuse a key that the tool does not know.

    Args:
        table: The TOML table.
        keys: The keys it may have.
        where: The table's name, for errors.

    Returns:
        None

    Raises:
        ConfigError: If a key is unknown, or ``table`` is no table.
    """
    if not isinstance(table, dict):
        raise ConfigError(f"{where} must be a table")
    if unknown := sorted(set(table) - keys):
        raise ConfigError(f"{where}: unknown keys: {', '.join(unknown)}")


def _text(table: Mapping[str, Any], key: str, where: str, default: str | None = None) -> str:
    """Read one string.

    Args:
        table: The TOML table.
        key: The key.
        where: The table's name, for errors.
        default: The value when the key is absent; ``None`` makes the key required.

    Returns:
        str: The value.

    Raises:
        ConfigError: If the value is absent and required, empty, or not a string.
    """
    if key not in table and default is not None:
        return default
    value = table.get(key)
    if not isinstance(value, str) or not value:
        raise ConfigError(f"{where}: {key} must be a non-empty string")
    return value


def _list(
    table: Mapping[str, Any], key: str, where: str, *, empty: bool = False
) -> tuple[str, ...]:
    """Read one list of strings.

    Args:
        table: The TOML table.
        key: The key.
        where: The table's name, for errors.
        empty: True when the key may be absent or the list empty.

    Returns:
        tuple[str, ...]: The strings.

    Raises:
        ConfigError: If the value is not a list of non-empty strings, or empty when it must not be.
    """
    value = table.get(key, [] if empty else None)
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise ConfigError(f"{where}: {key} must be a list of non-empty strings")
    if not value and not empty:
        raise ConfigError(f"{where}: {key} must not be empty")
    return tuple(value)


def _tests(data: Mapping[str, Any], sizes: tuple[str, ...], size: str) -> dict[str, Test]:
    """Read ``[tests.*]``.

    Args:
        data: The whole file.
        sizes: Every size, smallest first.
        size: The size of a test that names none.

    Returns:
        dict[str, Test]: The tests by name, in file order.

    Raises:
        ConfigError: If a test is malformed or names an unknown size.
    """
    tests = {}
    for name, table in data["tests"].items():
        where = f"[tests.{name}]"
        _known(table, {"what", "command", "sizes"}, where)
        own = _list(table, "sizes", where, empty=True) or (size,)
        if unknown := [s for s in own if s not in sizes]:
            raise ConfigError(f"{where}: unknown size: {', '.join(unknown)}")
        test = Test(
            name=name,
            what=_text(table, "what", where),
            command=_list(table, "command", where),
            sizes=tuple(s for s in sizes if s in own),
        )
        try:
            needs = test.needs()
        except ValueError as exc:
            raise ConfigError(f"{where}: command: {exc}") from exc
        if missing := [n for n in needs if n not in data.get("needs", {})]:
            raise ConfigError(f"{where}: no [needs.{missing[0]}] table")
        tests[name] = test
    return tests


def _needs(data: Mapping[str, Any]) -> dict[str, Need]:
    """Read ``[needs.*]``.

    Args:
        data: The whole file.

    Returns:
        dict[str, Need]: The files that tests take, by environment variable.

    Raises:
        ConfigError: If a table is malformed, or has only one of ``fetch`` and ``file``.
    """
    needs = {}
    for name, table in data.get("needs", {}).items():
        where = f"[needs.{name}]"
        _known(table, {"what", "fetch", "file"}, where)
        fetch = _list(table, "fetch", where, empty=True)
        need = Need(_text(table, "what", where), fetch, _text(table, "file", where, ""))
        if bool(need.fetch) != bool(need.file):
            raise ConfigError(f"{where}: fetch and file go together")
        needs[name] = need
    return needs


def _area(
    table: Mapping[str, Any], where: str, tests: Mapping[str, Test], sizes: tuple[str, ...]
) -> Area:
    """Read one ``[[areas]]`` table, or the tests of ``[packages]``.

    Args:
        table: The TOML table, with ``name``, ``tests`` and the optional ``paths`` and ``size``.
        where: The table's name, for errors.
        tests: The long tests.
        sizes: Every size.

    Returns:
        Area: The area.

    Raises:
        ConfigError: If a test or the size is unknown, or a value is malformed.
    """
    value = table.get("tests")
    names = None if value == EVERY else _list(table, "tests", where, empty="tests" in table)
    if unknown := [n for n in names or () if n not in tests]:
        raise ConfigError(f"{where}: unknown test: {', '.join(unknown)}")
    size = _text(table, "size", where, "")
    if size and size not in sizes:
        raise ConfigError(f"{where}: unknown size: {size}")
    paths = _list(table, "paths", where, empty=where == PACKAGES)
    return Area(_text(table, "name", where), patterns(paths), names, size)


def _packages(
    data: Mapping[str, Any], tests: Mapping[str, Test], sizes: tuple[str, ...]
) -> Packages | None:
    """Read the optional ``[packages]`` table.

    Args:
        data: The whole file.
        tests: The long tests.
        sizes: Every size.

    Returns:
        Packages | None: How a changed lock file is read, or ``None``.

    Raises:
        ConfigError: If the table is malformed.
    """
    table = data.get("packages")
    if table is None:
        return None
    where = PACKAGES
    keys = {"lock", "project", "export", "flags_file", "flags_regex", "quiet_keys"}
    _known(table, keys | {"name", "tests", "size"}, where)
    return Packages(
        lock=_text(table, "lock", where),
        project=_text(table, "project", where),
        export=_list(table, "export", where),
        flags_file=_text(table, "flags_file", where, ""),
        flags_regex=_text(table, "flags_regex", where, ""),
        quiet_keys=frozenset(_list(table, "quiet_keys", where, empty=True)),
        area=_area(table, where, tests, sizes),
    )


def _parse(data: Mapping[str, Any]) -> Config:
    """Turn the parsed file into the configuration.

    Args:
        data: The whole file.

    Returns:
        Config: The settings.

    Raises:
        ConfigError: If a key is unknown, missing or malformed.
    """
    top = {"work", "record", "run_with", "sizes", "size", "unset", "build", "package"}
    _known(data, top | {"tests", "needs", "areas", "packages"}, "the file")
    sizes, size = _list(data, "sizes", "the file"), _text(data, "size", "the file")
    if size not in sizes:
        raise ConfigError(f"the file: size must be one of {', '.join(sizes)}")
    if not isinstance(data.get("tests"), dict) or not data["tests"]:
        raise ConfigError("the file: no [tests.*] table")
    tests = _tests(data, sizes, size)
    areas = []
    for number, table in enumerate(data.get("areas", []), start=1):
        where = f"[[areas]] number {number}"
        _known(table, {"name", "paths", "tests", "size"}, where)
        areas.append(_area(table, where, tests, sizes))
    return Config(
        work=_text(data, "work", "the file"),
        record=_text(data, "record", "the file"),
        run_with=_text(data, "run_with", "the file"),
        sizes=sizes,
        size=size,
        unset=_list(data, "unset", "the file", empty=True),
        build=_list(data, "build", "the file"),
        package=_text(data, "package", "the file"),
        tests=tests,
        needs=_needs(data),
        areas=tuple(areas),
        packages=_packages(data, tests, sizes),
    )


def load_config(path: Path) -> Config:
    """Read and check the configuration file.

    Args:
        path: The TOML file.

    Returns:
        Config: The settings.

    Raises:
        ConfigError: If the file cannot be read or a value is invalid.
    """
    try:
        return _parse(tomllib.loads(path.read_text(encoding="utf-8")))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"cannot read it: {exc}") from exc
