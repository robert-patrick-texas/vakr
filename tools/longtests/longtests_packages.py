# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Read what changed in the lock file and the project file: does it ship, or is it for tests?

A lock file changes at almost every release. Most of those changes are of the tests or
the lint, and prove nothing when a long test runs again. A package that ships is
another matter. So this module asks the project's own export command, the one that the
build uses, which packages ship at each of the two commits, and compares the answers.
A change that it cannot read belongs to every long test.

Dependencies:
    tomllib: Reads the project file.
    subprocess: Runs the export command in a folder of its own, without a shell.

Safety:
    Works on copies of the two files in a temporary folder.

Example:
    >>> sorted(changed_keys({"tool": {"a": 1, "b": 2}}, {"tool": {"a": 1, "b": 3}}))
    ['tool.b']
"""

import re
import shlex
import subprocess
import tempfile
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from longtests_git import Git, GitError
from longtests_model import Area, Packages, patterns

NOTHING = Area("packages of the tests, the lint or the build alone", patterns([]), ())


class UnreadableError(Exception):
    """The change of the packages cannot be read."""


def changed_keys(old: Mapping[str, Any], new: Mapping[str, Any]) -> set[str]:
    """Name the keys of a project file that differ, two levels deep.

    Args:
        old: The parsed file of the first commit.
        new: The parsed file of the second commit.

    Returns:
        set[str]: Such as ``tool.ruff`` or ``project.dependencies``.

    Raises:
        None
    """
    keys = set()
    for top in {*old, *new}:
        before, after = old.get(top), new.get(top)
        if before == after:
            continue
        if isinstance(before, dict) and isinstance(after, dict):
            names = {*before, *after}
            keys |= {f"{top}.{n}" for n in names if before.get(n) != after.get(n)}
        elif isinstance(table := before or after, dict):
            keys |= {f"{top}.{n}" for n in table}
        else:
            keys.add(top)
    return keys


def shipped(packages: Packages, git: Git, commit: str) -> bytes:
    """Ask the export command which packages ship at a commit.

    Args:
        packages: The two files and the command.
        git: The repository.
        commit: The commit.

    Returns:
        bytes: What the command printed.

    Raises:
        UnreadableError: If the command fails or prints nothing, or its flags are not found.
        GitError: If the commit lacks one of the files.
    """
    flags: list[str] = []
    if packages.flags_file:
        text = git.read(commit, packages.flags_file).decode(errors="replace")
        found = re.search(packages.flags_regex, text, re.MULTILINE)
        if not found:
            raise UnreadableError(f"{packages.flags_file} does not say what ships")
        flags = shlex.split(found[1])
    with tempfile.TemporaryDirectory(prefix="longtests-") as tmp:
        for path in (packages.lock, packages.project):
            (Path(tmp) / Path(path).name).write_bytes(git.read(commit, path))
        try:
            done = subprocess.run(  # noqa: S603 - the project's own command, no shell
                [*packages.export, *flags], cwd=tmp, capture_output=True, check=True
            )
        except (OSError, subprocess.CalledProcessError) as exc:
            raise UnreadableError(f"{packages.export[0]}: {exc}") from exc
    if not done.stdout.strip():
        raise UnreadableError(f"{packages.export[0]} printed nothing")
    return done.stdout


def judge(packages: Packages, git: Git, old: str, new: str) -> Area:
    """Say which long tests a change of the two files belongs to.

    Args:
        packages: The two files and how to read them.
        git: The repository.
        old: The commit that passed.
        new: The commit under test.

    Returns:
        Area: The tests of a package that ships, no test, or every test.

    Raises:
        None
    """
    every = Area("", patterns([]), None)
    try:
        before, after = (
            tomllib.loads(git.read(commit, packages.project).decode()) for commit in (old, new)
        )
        if loud := sorted(changed_keys(before, after) - packages.quiet_keys):
            return Area(f"{', '.join(loud)} in {packages.project}", every.paths, None)
        if shipped(packages, git, old) != shipped(packages, git, new):
            return packages.area
    except (GitError, UnreadableError, ValueError) as exc:
        return Area(f"packages that the tool cannot read: {exc}", every.paths, None)
    return NOTHING
