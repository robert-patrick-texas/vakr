# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Decide which long tests must run again, and say why.

A test is not due when it passed, at the size asked for or a larger one, on a commit
whose tree differs from the one under test only in paths that do not belong to it.
The map says which paths belong to which test. A path that the map does not know
belongs to every test. A later failure with the same code makes the test due again.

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

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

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
            Verdict: The size to run and the reason.

        Raises:
            GitError: If git fails.
        """
        now = now or datetime.now(UTC)
        top = self.config.fit(test, size)
        areas = [*self.config.areas, *([p.area] if (p := self.config.packages) else [])]
        mine = [a for a in areas if a.size and (a.tests is None or test.name in a.tests)]
        levels = {top, *(self._need(test, a, top) for a in mine)}
        for level in sorted(levels, key=self.config.sizes.index, reverse=True):
            found = self._at(test, level, top, now)
            if found.size:
                return found
        return self._at(test, top, top, now)

    def _at(self, test: Test, level: str, top: str, now: datetime) -> Verdict:
        """Judge one size of a test.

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
        rank = self.config.sizes.index
        known = [s for s in self.config.sizes if rank(s) >= rank(level)]
        passes = [
            (number, run)
            for number, run in enumerate(self.runs)
            if run.test == test.name and run.passed and run.size in known
            and self.changes(run.commit) is not None
        ]  # fmt: skip
        if not passes:
            return Verdict(test, level, "No pass is on record for a commit that this clone holds.")
        for number, run in list(reversed(passes))[:RECENT]:
            if not self._of_test(test, run.commit, level, top):
                said = text.passed(run, now)
                if failed := self._failed_since(test, number, level, top):
                    return Verdict(test, level, f"{said} {text.failed(failed, now)}")
                return Verdict(test, "", f"{said} Nothing that belongs to it changed since.")
        newest = passes[-1][1]
        changes = self._of_test(test, newest.commit, level, top) or ()
        return Verdict(test, level, f"{text.passed(newest, now)} {text.changed(changes)}")

    def _failed_since(self, test: Test, number: int, level: str, top: str) -> Run | None:
        """Find a later failure of a test with the same code.

        Args:
            test: The test.
            number: The place of the pass in the record.
            level: The size.
            top: The size asked for.

        Returns:
            Run | None: The newest such failure. One whose commit this clone does not hold
            counts, because nobody can say that its code was different.

        Raises:
            GitError: If git fails.
        """
        later = [r for r in self.runs[number + 1 :] if r.test == test.name and not r.passed]
        return next(
            (r for r in reversed(later) if not self._of_test(test, r.commit, level, top)), None
        )
