# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""The values that longtests works with: a test, an area of the map, the configuration.

longtests is portable (blueprint section 29): which long tests a project has, how
each one starts, what it needs and which paths belong to it are data, not code.
``longtests_config`` fills these values from ``longtests.toml``.

Dependencies:
    glob, re: Turn a path pattern into a regular expression.

Safety:
    Read-only.

Example:
    >>> area = Area("documents", patterns(["docs/**", "*.md"]), ())
    >>> area.holds("docs/a/b.md"), area.holds("src/a.md")
    (True, False)
"""

import glob
import re
import string
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

BUILT_IN = frozenset({"work", "package", "size"})
"""Placeholders of a command that the tool fills itself; any other names a ``[needs]`` table."""


@dataclass(frozen=True, slots=True)
class Test:
    """One long test. Immutable.

    Attributes:
        name: Its name in the record and on the command line.
        what: What it is, for a person.
        command: Argument list that runs it, with placeholders.
        sizes: The sizes it has, smallest first.
    """

    name: str
    what: str
    command: tuple[str, ...]
    sizes: tuple[str, ...]

    def placeholders(self) -> tuple[str, ...]:
        """Name every placeholder of the command.

        Args:
            None

        Returns:
            tuple[str, ...]: The names, each one once.

        Raises:
            ValueError: If a placeholder is malformed.
        """
        fields = [f for part in self.command for _, f, _, _ in string.Formatter().parse(part) if f]
        return tuple(dict.fromkeys(fields))

    def needs(self) -> tuple[str, ...]:
        """Name the files that the command takes beside the package under test.

        Args:
            None

        Returns:
            tuple[str, ...]: The placeholders that the tool does not fill itself.

        Raises:
            ValueError: If a placeholder is malformed.
        """
        return tuple(name for name in self.placeholders() if name not in BUILT_IN)

    def problem(self, needs: Collection[str]) -> str:
        """Say why a pass of this command would say more than what ran.

        Args:
            needs: The names of the ``[needs]`` tables.

        Returns:
            str: The first mistake in the command, or ``""``.

        Raises:
            None
        """
        try:
            used = self.placeholders()
        except ValueError as exc:
            return f"command: {exc}"
        if missing := [name for name in self.needs() if name not in needs]:
            return f"no [needs.{missing[0]}] table"
        if "package" not in used:
            return "command has no {package}, so it tests something else"
        if len(self.sizes) > 1 and "size" not in used:
            return "command has no {size}, so every size runs the same"
        return ""


@dataclass(frozen=True, slots=True)
class Need:
    """A file that a test takes beside the package under test. Immutable.

    Attributes:
        what: What the file is, for a person.
        fetch: Argument list that gets it; empty when the environment names the file.
        file: Glob pattern of the file that ``fetch`` leaves.
    """

    what: str
    fetch: tuple[str, ...] = ()
    file: str = ""


@dataclass(frozen=True, slots=True)
class Area:
    """Paths that belong to the same long tests. Immutable.

    Attributes:
        name: What the paths are, for the reason that a person reads.
        paths: One expression for every pattern.
        tests: The tests they belong to; ``None`` means every test, and empty means none.
        size: The size that is enough for a change here; empty means the size asked for.
    """

    name: str
    paths: re.Pattern[str]
    tests: tuple[str, ...] | None
    size: str = ""

    def holds(self, path: str) -> bool:
        """Tell whether a path is of this area.

        Args:
            path: A path relative to the repository root.

        Returns:
            bool: True when one of the patterns matches the whole path.

        Raises:
            None
        """
        return self.paths.match(path) is not None


@dataclass(frozen=True, slots=True)
class Packages:
    """How a change to the lock file and the project file is read. Immutable.

    Attributes:
        lock: The lock file's path.
        project: The project file's path.
        export: Argument list that prints the packages that ship, run beside the two files.
        flags_file: File that holds more arguments for ``export``; empty means none.
        flags_regex: Expression whose first group is those arguments.
        quiet_keys: Keys of the project file that change no long test, such as ``tool.ruff``.
        area: The tests of a package that ships.
    """

    lock: str
    project: str
    export: tuple[str, ...]
    flags_file: str
    flags_regex: str
    quiet_keys: frozenset[str]
    area: Area


@dataclass(frozen=True, slots=True)
class Config:
    """Everything that longtests reads from the project. Immutable.

    Attributes:
        work: Folder for the package and the logs, relative to the repository root.
        record: The record's file name, in git's common folder.
        run_with: The command that runs what is due, for the last line.
        sizes: Every size, smallest first.
        size: The size that counts when none is asked for.
        unset: Patterns of environment variables that no command inherits.
        build: Argument list that builds the package under test.
        package: Glob pattern of the package that ``build`` leaves.
        tests: The long tests by name.
        needs: The files that tests take, by environment variable.
        areas: The map; the first area that holds a path decides.
        packages: How a changed lock file is read; ``None`` leaves it to the map.
    """

    work: str
    record: str
    run_with: str
    sizes: tuple[str, ...]
    size: str
    unset: tuple[str, ...]
    build: tuple[str, ...]
    package: str
    tests: Mapping[str, Test]
    needs: Mapping[str, Need]
    areas: tuple[Area, ...]
    packages: Packages | None

    def fit(self, test: Test, size: str) -> str:
        """Return the size that a test runs when ``size`` is asked for.

        Args:
            test: The test.
            size: One of ``sizes``.

        Returns:
            str: Its largest size up to ``size``, or its smallest when all are larger.

        Raises:
            ValueError: If ``size`` is unknown.
        """
        rank = self.sizes.index(size)
        return next((s for s in reversed(test.sizes) if self.sizes.index(s) <= rank), test.sizes[0])

    def recipe(self, test: Test) -> str:
        """Write how a test runs, so that the record can say how it ran.

        Args:
            test: The test.

        Returns:
            str: The variables it does not get, the build, the files it takes and its own
            command, with the placeholders as they stand in the file.

        Raises:
            KeyError: If the command names a file that ``needs`` does not have.
        """
        fetched = (self.needs[name].fetch for name in test.needs())
        steps = (("unset", *self.unset), self.build, *fetched, test.command)
        return "; ".join(" ".join(step) for step in steps if step)


def patterns(globs: Sequence[str]) -> re.Pattern[str]:
    """Build one expression from path patterns: ``*`` stays in a folder, ``**`` spans them.

    Args:
        globs: Patterns relative to the repository root.

    Returns:
        re.Pattern[str]: Matches a path that any of the patterns matches whole.

    Raises:
        None
    """
    parts = [glob.translate(g, recursive=True, include_hidden=True, seps="/") for g in globs]
    return re.compile("|".join(parts))
