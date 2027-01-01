# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Build the package from the commit, run long tests side by side, and write the record.

Only a run that this module started is on the record, so a line always means the same:
a clean tree, a package built from that commit, and the command of the configuration
with none of the settings that a person may have in the environment. When the tree
differs after the build, nothing runs, and when it differs after a test, its pass is not
written: nobody knows what ran. A run that was stopped is not written at all.

Dependencies:
    longtests_process: Starts and stops each command.
    longtests_record: The line of each run.

Safety:
    Removes only the package of an earlier run, in its own work folder.

Example:
    >>> Runner(config, git, os.environ, print).run(todo)  # doctest: +SKIP
    True
"""

import hashlib
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

from longtests_git import Git
from longtests_model import Config, Need, Test
from longtests_process import Job, StoppedError, clean, start, stop, tail
from longtests_record import FAIL, PASS, Run, append
from longtests_text import length


class RunError(Exception):
    """A long test, or all of them, cannot start."""


class Runner:
    """Runs long tests for one commit. Not thread-safe; use one for each call of the tool."""

    def __init__(
        self, config: Config, git: Git, environ: Mapping[str, str], say: Callable[[str], None]
    ) -> None:
        """Prepare the folders and the values of this run.

        Args:
            config: The tests and how to build.
            git: The repository.
            environ: The process environment.
            say: Prints one line.

        Returns:
            None

        Raises:
            RunError: If the tree is not clean.
            GitError: If git fails.
            OSError: If the work folder cannot be made.
        """
        if git.dirty():
            raise RunError("the tree has changes; commit them, so that the record names what ran")
        self.config, self.git, self.say, self.given = config, git, say, environ
        self.commit = git.head()
        self.env = clean(environ, config.unset)
        work = git.repo / config.work
        self.logs = work / "logs"
        self.logs.mkdir(parents=True, exist_ok=True)
        self.values = {"work": str(work)}
        self.stamp = f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{self.commit[:12]}"
        self.record = git.common_folder() / config.record

    def _start(self, name: str, size: str, command: Sequence[str]) -> Job:
        """Start a step or a test, and say so.

        Args:
            name: Its name.
            size: The test's size, or empty.
            command: Argument list with placeholders.

        Returns:
            Job: The running command.

        Raises:
            RunError: If its program cannot start.
        """
        log = self.logs / f"{self.stamp}-{name}.log"
        filled = [part.format_map({**self.values, "size": size}) for part in command]
        try:
            job = start(name, size, filled, self.git.repo, self.env, log)
        except OSError as exc:
            raise RunError(f"{name} cannot start: {exc}") from exc
        self.say(f"start: {name}{f' ({size})' if size else ''}; its log: {log}")
        return job

    def _step(self, name: str, command: Sequence[str], pattern: str) -> Path:
        """Run one command to its end, and find the file that it leaves.

        Args:
            name: The step.
            command: Argument list with placeholders.
            pattern: Glob pattern of the file, with placeholders. Files of an earlier run
                that match are removed first: they may be of another version.

        Returns:
            Path: The file.

        Raises:
            RunError: If the command fails, or leaves no file or several.
            StoppedError: If a signal came; the command was stopped.
        """
        path = Path(pattern.format_map(self.values))
        for old in path.parent.glob(path.name):
            old.unlink()
        job = self._start(name, "", command)
        try:
            status = job.process.wait()
        except StoppedError:
            self._stop([job])
            raise
        if status != 0:
            raise RunError(f"{name} failed (exit {status}):\n{tail(job.log)}")
        self.say(f"end: {name}, {length(job.seconds())}")
        found = sorted(path.parent.glob(path.name))
        if len(found) != 1:
            raise RunError(f"{name} left {len(found)} files {path}, and not one")
        return found[0]

    def _stop(self, jobs: Sequence[Job]) -> None:
        """Stop jobs, and name those that do not end.

        Args:
            jobs: The jobs.

        Returns:
            None

        Raises:
            None
        """
        self.say(f"stop: {', '.join(j.name for j in jobs)}; they remove what they made")
        for job in stop(jobs):
            self.say(f"{job.name} still runs (process group {job.process.pid}); look at it")

    def _file(self, name: str, need: Need) -> str:
        """Find a file that a test takes beside the package.

        Args:
            name: The environment variable that names it, when it has no command to get it.
            need: What it is, and how to get it.

        Returns:
            str: Its absolute path.

        Raises:
            RunError: If it is not there and cannot be fetched.
            StoppedError: If a signal came.
        """
        if need.fetch:  # never from the environment: the record would not say so
            return str(self._step(name.lower(), need.fetch, need.file))
        if not (given := self.given.get(name)):
            raise RunError(f"set {name} to {need.what}")
        if not (path := Path(given).expanduser()).is_file():
            raise RunError(f"{name} names no file: {given}")
        return str(path.absolute())

    def _ready(self, todo: Sequence[tuple[Test, str]]) -> list[tuple[Test, str]]:
        """Find the files that the tests take, and say which tests cannot run.

        Args:
            todo: Each test with its size.

        Returns:
            list[tuple[Test, str]]: Those that can run.

        Raises:
            StoppedError: If a signal came.
        """
        ready = []
        for test, size in todo:
            try:
                for name in test.needs():
                    if name not in self.values:
                        self.values[name] = self._file(name, self.config.needs[name])
            except RunError as exc:
                self.say(f"{test.name} cannot run: {exc}")
            else:
                ready.append((test, size))
        return ready

    def run(self, todo: Sequence[tuple[Test, str]]) -> bool:
        """Build the package, and run tests side by side.

        Args:
            todo: Each test with its size.

        Returns:
            bool: True when every one of them ran and passed.

        Raises:
            RunError: If the build fails, or the tree differs after it.
            StoppedError: If a signal came; the tests were stopped.
            OSError: If the record cannot be written.
        """
        package = self._step("build", self.config.build, self.config.package)
        if self._moved():
            raise RunError("the tree changed while the package was built, so nothing ran")
        self.values["package"] = str(package)
        with package.open("rb") as handle:
            digest = hashlib.file_digest(handle, "sha256").hexdigest()
        jobs: list[Job] = []
        passed = 0
        try:
            for test, size in self._ready(todo):
                try:
                    jobs.append(self._start(test.name, size, test.command))
                except RunError as exc:
                    self.say(str(exc))
            while jobs:
                time.sleep(0.2)
                for job in [j for j in jobs if j.process.poll() is not None]:
                    jobs.remove(job)
                    passed += self._ended(job, digest)
        finally:
            if jobs:  # a signal or an error: nothing may run on without its record
                self._stop(jobs)
        return passed == len(todo)

    def _moved(self) -> bool:
        """Tell whether the checkout is no longer the clean commit that the run started on.

        Args:
            None

        Returns:
            bool: True when it has changes, or is on another commit.

        Raises:
            GitError: If git fails.
        """
        return self.git.dirty() or self.git.head() != self.commit

    def _ended(self, job: Job, digest: str) -> bool:
        """Write the record of a test that ended, and say how it went.

        Args:
            job: The test.
            digest: SHA-256 of the package.

        Returns:
            bool: True for a pass that is on the record.

        Raises:
            GitError: If git fails.
            OSError: If the record cannot be written.
        """
        seconds, passed = job.seconds(), job.process.returncode == 0
        ended = f"{job.name} ({job.size}), {length(seconds)}"
        if passed and self._moved():
            self.say(f"NOT COUNTED: {ended}: it passed, but the tree changed while it ran")
            return False
        append(
            self.record,
            Run(
                test=job.name,
                size=job.size,
                commit=self.commit,
                result=PASS if passed else FAIL,
                start=job.start.isoformat(timespec="seconds"),
                seconds=round(seconds),
                package=digest,
                log=str(job.log),
                command=self.config.recipe(self.config.tests[job.name]),
            ),
        )
        if passed:
            self.say(f"pass: {ended}")
        else:
            self.say(f"FAIL: {ended}, exit {job.process.returncode}: {job.log}\n{tail(job.log)}")
        return passed
