# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Decide which long tests must run again, and say why.

A test is not due when it passed, at the size asked for or a larger one, on a commit
whose tree differs from the one under test only in paths that do not belong to it, and
it ran then as it would run now. The map says which paths belong to which test. A path
that the map does not know belongs to every test. A failure with the same code, or at a
size above the one asked for, makes the test due until it passes at the size that failed.

The commit that passed need not be an ancestor: two trees are compared, so a pass on a
branch counts after the merge, and a pass of ``main`` still counts after a run on a branch.

Dependencies:
    longtests_git: The changed paths.
    longtests_packages: What a changed lock file means.
    longtests_record: The runs.
    longtests_text: The sentences of a reason.

Safety:
    Read-only. Every doubt makes a test due.

Example:
    >>> UNKNOWN.tests is None  # every test
    True
"""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import islice

import longtests_text as text
from longtests_git import Git
from longtests_model import Area, Config, Test, patterns
from longtests_packages import judge
from longtests_record import Run

UNKNOWN = Area("the map does not know it", patterns([]), None)
RECENT = 20
"""Passes of one test that are compared, newest first, before it is due."""


@dataclass(frozen=True, slots=True)
class Verdict:
    """Whether one test is due. Immutable.

    Attributes:
        test: The test.
        size: The size it must run at, or ``""`` when it is not due.
        reason: Why, in sentences for a person.
    """

    test: Test
    size: str
    reason: str


class Judge:
    """Compares the record with one commit. Keeps each comparison, so no diff runs twice."""

    def __init__(self, config: Config, git: Git, runs: Sequence[Run], head: str) -> None:
        """Remember what to compare.

        Args:
            config: The tests and the map.
            git: The repository.
            runs: The record, oldest first.
            head: The commit under test.

        Returns:
            None

        Raises:
            None
        """
        self.config, self.git, self.runs, self.head = config, git, tuple(runs), head
        self._changes: dict[str, tuple[tuple[str, Area], ...] | None] = {}

    def area_of(self, path: str) -> Area:
        """Find a path on the map.

        Args:
            path: A path relative to the repository root.

        Returns:
            Area: The first area that holds it, or ``UNKNOWN``.

        Raises:
            None
        """
        return next((a for a in self.config.areas if a.holds(path)), UNKNOWN)

    def changes(self, commit: str) -> tuple[tuple[str, Area], ...] | None:
        """List what differs between a commit and the one under test.

        Args:
            commit: The commit of a run.

        Returns:
            tuple[tuple[str, Area], ...] | None: Each changed path with its area, or ``None``
            when this clone does not hold the commit.

        Raises:
            GitError: If git fails.
        """
        if commit not in self._changes:
            self._changes[commit] = self._compare(commit) if self.git.holds(commit) else None
        return self._changes[commit]

    def _compare(self, commit: str) -> tuple[tuple[str, Area], ...]:
        """Compare one commit that the clone holds; ``changes`` keeps the answer.

        Args:
            commit: The commit of a run.

        Returns:
            tuple[tuple[str, Area], ...]: Each changed path with its area.

        Raises:
            GitError: If git fails.
        """
        paths = self.git.changed(commit, self.head)
        packages = self.config.packages
        special = {packages.lock, packages.project} if packages else set()
        found = [(p, self.area_of(p)) for p in paths if p not in special]
        if packages and (touched := [p for p in paths if p in special]):
            area = judge(packages, self.git, commit, self.head)
            found += [(p, area) for p in touched]
        return tuple(found)

    def _of_test(
        self, test: Test, commit: str, level: str, top: str
    ) -> tuple[tuple[str, Area], ...] | None:
        """List the changes since a commit that ask for a test at a size.

        Args:
            test: The test.
            commit: The commit of a run.
            level: The size.
            top: The size asked for, which a change needs unless its area names a smaller one.

        Returns:
            tuple[tuple[str, Area], ...] | None: The changes, or ``None`` for an unknown commit.

        Raises:
            GitError: If git fails.
        """
        changes = self.changes(commit)
        if changes is None:
            return None
        rank = self.config.sizes.index
        return tuple(
            (path, area)
            for path, area in changes
            if (area.tests is None or test.name in area.tests)
            and rank(self._need(test, area, top)) >= rank(level)
        )

    def _need(self, test: Test, area: Area, top: str) -> str:
        """Return the size that a change in an area needs, never above ``top``.

        Args:
            test: The test.
            area: The area.
            top: The size asked for.

        Returns:
            str: One of the test's sizes.

        Raises:
            None
        """
        return min(self.config.fit(test, area.size or top), top, key=self.config.sizes.index)

    def verdict(self, test: Test, size: str, now: datetime | None = None) -> Verdict:
        """Say whether a test is due.

        Args:
            test: The test.
            size: The size asked for.
            now: The time, for the age of a run; ``None`` means the clock.

        Returns:
            Verdict: The size to run and the reason. A failure can ask for a larger size than
            ``size``: what only the night's run found, only the night's run can clear.

        Raises:
            GitError: If git fails.
        """
        now = now or datetime.now(UTC)
        rank = self.config.sizes.index
        top = self.config.fit(test, size)
        areas = [*self.config.areas, *([p.area] if (p := self.config.packages) else [])]
        mine = [a for a in areas if a.size and (a.tests is None or test.name in a.tests)]
        levels = {top, *(self._need(test, a, top) for a in mine)}
        judged = [self._at(test, s, top, now) for s in sorted(levels, key=rank, reverse=True)]
        found = next((v for v in judged if v.size), judged[0])
        if not (failures := self._failures(test, top)):
            return found
        run, ran = max(failures, key=lambda f: rank(f[1]))
        due = max(found.size or ran, ran, key=rank)
        return Verdict(test, due, f"{found.reason} {text.failed(run, now)}")

    def _at(self, test: Test, level: str, top: str, now: datetime) -> Verdict:
        """Judge the passes of a test at one size.

        Args:
            test: The test.
            level: The size.
            top: The size asked for.
            now: The time.

        Returns:
            Verdict: Due at ``level``, or not due.

        Raises:
            GitError: If git fails.
        """
        newest = None
        for run in islice(self._passes(test, level), RECENT):
            newest = newest or run
            if self._stands(test, run, level, top):
                said = text.passed(run, now)
                return Verdict(test, "", f"{said} Nothing that belongs to it changed since.")
        if newest is None:
            return Verdict(test, level, "No pass is on record for a commit that this clone holds.")
        changes = self._of_test(test, newest.commit, level, top)
        why = text.changed(changes) if changes else "How it is built or started changed since."
        return Verdict(test, level, f"{text.passed(newest, now)} {why}")

    def _passes(self, test: Test, level: str, after: int = -1) -> Iterator[Run]:
        """Give the passes of a test on commits that this clone holds, newest first.

        Args:
            test: The test.
            level: The smallest size that counts.
            after: A place in the record; only later runs are given.

        Yields:
            Run: A pass at ``level`` or a larger size.

        Raises:
            GitError: If git fails.
        """
        enough = self.config.sizes[self.config.sizes.index(level) :]
        for run in reversed(self.runs[after + 1 :]):
            fits = run.test == test.name and run.passed and run.size in enough
            if fits and self.changes(run.commit) is not None:
                yield run

    def _stands(self, test: Test, run: Run, level: str, top: str) -> bool:
        """Tell whether a pass holds for the commit under test.

        Args:
            test: The test.
            run: A pass.
            level: The size.
            top: The size asked for.

        Returns:
            bool: True when it ran as the configuration says now, on the same code.

        Raises:
            GitError: If git fails.
        """
        same = run.command == self.config.recipe(test)
        return same and self._of_test(test, run.commit, level, top) == ()

    def _failures(self, test: Test, top: str) -> list[tuple[Run, str]]:
        """Find the failures that no later pass at the same size or a larger one has answered.

        A failure of other code says nothing, unless it ran at a size above ``top``: no run
        of ``top`` can find it again. Every failure is looked at, however old.

        Args:
            test: The test.
            top: The size asked for.

        Returns:
            list[tuple[Run, str]]: Each failure with its size, newest first. One whose commit
            this clone does not hold counts, because nobody can say that its code was
            different. A size that the test no longer has counts as ``top``.

        Raises:
            GitError: If git fails.
        """
        found = []
        for number, run in reversed(list(enumerate(self.runs))):
            if run.test != test.name or run.passed:
                continue
            ran = run.size if run.size in test.sizes else top
            level = min(ran, top, key=self.config.sizes.index)
            larger = ran != level  # no run of the size asked for can find it again
            if not larger and self._of_test(test, run.commit, level, top):
                continue  # another code failed
            later = self._passes(test, ran, number)
            if not any(larger or self._stands(test, p, level, top) for p in later):
                found.append((run, ran))
        return found
