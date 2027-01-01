# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""A small repository with long tests of its own, for the tests of longtests.

Its long tests are one-line shell commands, so the exit codes, the signals, the logs
and the record are real, and no test takes a second. ``uv`` is never called: a shell
command stands in for the export of the packages that ship.

Dependencies:
    pytest: Fixtures.
    git: The repository is a real one.

Safety:
    Writes only beneath ``tmp_path``.

Example:
    >>> lab.commit({"core/a.py": "1"})  # doctest: +SKIP
    '5f0c...'
"""

import signal
import subprocess
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from pathlib import Path

import longtests
import pytest
from longtests_config import load_config
from longtests_due import Judge, Verdict
from longtests_git import Git
from longtests_model import Config
from longtests_process import STOPS
from longtests_record import Run, append, read

NOW = datetime(2027, 1, 1, 3, 0, tzinfo=UTC)
"""Two hours after each run that ``Lab.ran`` puts on the record."""
CONFIG = """
work = "out"
record = "longtests.jsonl"
run_with = "make long-run"
sizes = ["quick", "release", "night"]
size = "release"
unset = ["LAB_*"]
build = ["sh", "-c", "mkdir -p {work}/pkg && cp core/a.py {work}/pkg/app_1.deb"]
package = "{work}/pkg/app_*.deb"

[tests.pair]
what = "two nodes"
command = ["sh", "-c", "echo pair {size} {package}; exit $(cat pair.exit)"]
sizes = ["quick", "release", "night"]

[tests.disk]
what = "one node"
command = ["sh", "-c", "echo disk; test -z \\"$LAB_SMALL\\"", "{package}"]

[[areas]]
name = "pages"
tests = []
paths = ["pages/**", "*.md"]

[[areas]]
name = "copying"
tests = ["pair"]
paths = ["copy/**", "pair.exit"]

[[areas]]
name = "the interpreter"
tests = ["pair"]
size = "quick"
paths = ["python.txt"]

[packages]
name = "a package that ships"
tests = ["pair"]
size = "quick"
lock = "app.lock"
project = "app.toml"
export = ["sh", "-c", "grep '^ships' app.lock"]
quiet_keys = ["tool.lint"]
"""
FILES = {
    ".gitignore": "out/\n",
    "core/a.py": "1",
    "copy/a.py": "1",
    "pages/a.py": "1",
    "pair.exit": "0",
    "python.txt": "3",
    "app.lock": "ships one 1\ntests two 1\n",
    "app.toml": "[project]\nname = 'app'\n[tool.lint]\nwidth = 1\n",
    "longtests.toml": CONFIG,
}


class Lab:
    """One repository, its configuration and its record. For one test."""

    def __init__(self, root: Path) -> None:
        """Make the repository with a first commit.

        Args:
            root: An empty folder.

        Returns:
            None

        Raises:
            subprocess.CalledProcessError: If git fails.
        """
        self.root = root
        self.git = Git(root)
        self._git("init", "--quiet", "--initial-branch=main")
        self.first = self.commit(FILES)

    def _git(self, *args: str) -> str:
        """Run git as a person with no configuration of their own.

        Args:
            *args: git's arguments.

        Returns:
            str: What it printed.

        Raises:
            subprocess.CalledProcessError: If git fails.
        """
        who = ("-c", "user.name=lab", "-c", "user.email=lab@example.com", "-c", "commit.gpgsign=0")
        command = ["git", "-C", str(self.root), *who, *args]
        return subprocess.run(  # noqa: S603 - fixed arguments, no shell
            command, capture_output=True, check=True, text=True
        ).stdout

    def commit(self, files: Mapping[str, str | None]) -> str:
        """Write files and commit them.

        Args:
            files: Path to content; ``None`` removes the file.

        Returns:
            str: The commit.

        Raises:
            subprocess.CalledProcessError: If git fails.
        """
        for name, text in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if text is None:
                path.unlink()
            else:
                path.write_text(text, encoding="utf-8")
        self._git("add", "--all")
        self._git("commit", "--quiet", "--message", "x")
        return self.git.head()

    def checkout(self, *args: str) -> None:
        """Move to another commit or branch.

        Args:
            *args: Arguments of ``git checkout``.

        Returns:
            None

        Raises:
            subprocess.CalledProcessError: If git fails.
        """
        self._git("checkout", "--quiet", *args)

    def config(self) -> Config:
        """Read the configuration of the working tree.

        Args:
            None

        Returns:
            Config: The settings.

        Raises:
            ConfigError: If it is not valid.
        """
        return load_config(self.root / "longtests.toml")

    @property
    def record(self) -> Path:
        """Name the record.

        Args:
            None

        Returns:
            Path: In git's common folder.

        Raises:
            GitError: If git fails.
        """
        return self.git.common_folder() / "longtests.jsonl"

    def ran(self, test: str, commit: str, result: str = "pass", size: str = "release") -> None:
        """Put a run on the record, as the configuration of the working tree starts it.

        Args:
            test: The test.
            commit: The commit.
            result: ``pass`` or ``fail``.
            size: The size.

        Returns:
            None

        Raises:
            OSError: If it cannot be written.
        """
        config, start = self.config(), "2027-01-01T01:00:00+00:00"
        command = config.recipe(config.tests[test])
        append(self.record, Run(test, size, commit, result, start, 60, "0" * 64, "x.log", command))

    def verdict(self, test: str, size: str = "release") -> Verdict:
        """Judge one test against ``HEAD``.

        Args:
            test: The test.
            size: The size asked for.

        Returns:
            Verdict: The size that it must run at, and the reason.

        Raises:
            GitError: If git fails.
        """
        config = self.config()
        judge = Judge(config, self.git, read(self.record)[0], self.git.head())
        return judge.verdict(config.tests[test], size, NOW)

    def dues(self, size: str = "release") -> dict[str, str]:
        """Judge both tests against ``HEAD``.

        Args:
            size: The size asked for.

        Returns:
            dict[str, str]: The size that each due test must run at.

        Raises:
            GitError: If git fails.
        """
        found = {name: self.verdict(name, size).size for name in self.config().tests}
        return {name: due for name, due in found.items() if due}

    def call(self, *args: str) -> int:
        """Call the tool on this repository.

        Args:
            *args: Its arguments.

        Returns:
            int: Its exit status.

        Raises:
            None
        """
        where = ["--config", str(self.root / "longtests.toml"), "--root", str(self.root)]
        return longtests.main([*where, *args])


@pytest.fixture
def lab(tmp_path: Path) -> Lab:
    """Give one test a repository of its own.

    Args:
        tmp_path: pytest's folder.

    Returns:
        Lab: With one commit and an empty record.

    Raises:
        subprocess.CalledProcessError: If git fails.
    """
    root = tmp_path / "lab"
    root.mkdir()
    return Lab(root)


@pytest.fixture(autouse=True)
def _signals() -> Iterator[None]:
    """Give the signals back to pytest after a run took them.

    Args:
        None

    Yields:
        None

    Raises:
        None
    """
    before = {s: signal.getsignal(s) for s in STOPS}
    yield
    for number, handler in before.items():
        signal.signal(number, handler)
