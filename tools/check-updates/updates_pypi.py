# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Check locked Python packages against PyPI, one by one.

Every direct dependency and dependency-group member in ``pyproject.toml`` is
compared with the version ``uv.lock`` pins, so ruff, ty, and runtime
libraries show up by name. ``updates_lock`` has the other view, the lockfile
as a whole.

Dependencies:
    tomllib: Reads ``pyproject.toml`` and ``uv.lock``.
    updates_checks: Shared task model and row helpers.

Safety:
    Read-only: both files are only parsed.

Example:
    >>> normalize_name("Mdit_Py.Plugins")
    'mdit-py-plugins'
"""

import functools
import re
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from updates_checks import Context, Outcome, Task, attempt, failed_task, make_row
from updates_report import Result


def normalize_name(name: str) -> str:
    """Normalize a Python package name as PEP 503 does.

    Args:
        name: Name as written, such as ``Mdit_Py.Plugins``.

    Returns:
        str: Lower-case name with runs of ``-_.`` replaced by ``-``.

    Raises:
        None
    """
    return re.sub(r"[-_.]+", "-", name).lower()


def direct_dependencies(pyproject: Path) -> list[str]:
    """List direct dependencies: runtime, optional extras, and every dependency group.

    Args:
        pyproject: Path to ``pyproject.toml``.

    Returns:
        list[str]: Normalized names in order of first appearance.

    Raises:
        OSError: If the file cannot be read.
        tomllib.TOMLDecodeError: If the file is not valid TOML.
    """
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    project = data.get("project", {})
    specs: list[object] = list(project.get("dependencies", []))
    for group in (project.get("optional-dependencies", {}), data.get("dependency-groups", {})):
        for members in group.values():
            specs.extend(members)
    names: list[str] = []
    for spec in specs:
        # Skip {include-group = "..."} tables; their members are listed anyway.
        match = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", spec if isinstance(spec, str) else "")
        if match and normalize_name(match[1]) not in names:
            names.append(normalize_name(match[1]))
    return names


def locked_versions(lockfile: Path) -> dict[str, str]:
    """Map each package in ``uv.lock`` to its locked version.

    Args:
        lockfile: Path to ``uv.lock``.

    Returns:
        dict[str, str]: Normalized name to version; the project itself,
        which has no registry version, is omitted.

    Raises:
        OSError: If the file cannot be read.
        tomllib.TOMLDecodeError: If the file is not valid TOML.
    """
    data = tomllib.loads(lockfile.read_text(encoding="utf-8"))
    return {
        normalize_name(p["name"]): p["version"] for p in data.get("package", []) if "version" in p
    }


def check_package(ctx: Context, name: str, locked: Outcome) -> list[Result]:
    """Compare one locked PyPI package with its latest release.

    Args:
        ctx: Task context.
        name: Normalized package name.
        locked: Locked version or why it is unknown.

    Returns:
        list[Result]: One row.

    Raises:
        None
    """
    latest = attempt(lambda: ctx.upstream.lookup("pypi", name))
    return [make_row(name, "pypi", locked, latest)]


def plan_pypi(ctx: Context, cfg: Mapping[str, Any]) -> tuple[list[Task], set[str]]:
    """Plan one task per direct dependency, dependency-group member, and extra name.

    Args:
        ctx: Task context.
        cfg: The ``[pypi]`` table.

    Returns:
        tuple[list[Task], set[str]]: Tasks, and the names they cover so the
        lockfile check does not report them twice.

    Raises:
        None
    """
    try:
        names = []
        if cfg.get("direct_dependencies", True):
            names = direct_dependencies(ctx.root / cfg.get("pyproject", "pyproject.toml"))
        locked = locked_versions(ctx.root / cfg.get("lockfile", "uv.lock"))
    except (OSError, ValueError) as exc:
        return [failed_task("PyPI dependencies", "pypi", str(exc))], set()
    for extra in map(normalize_name, cfg.get("extra", [])):
        if extra not in names:
            names.append(extra)
    tasks = []
    for name in names:
        current = (locked[name], "") if name in locked else ("", "not in the lockfile")
        tasks.append(Task(name, "pypi", functools.partial(check_package, ctx, name, current)))
    return tasks, set(names)
