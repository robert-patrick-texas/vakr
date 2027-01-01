# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Ask git what longtests needs to know: the commit, the clean tree, the changed paths.

The record compares the tree of a commit that passed with the tree of ``HEAD``, so
each question here is about whole commits. Uncommitted work is only ever reported.

Dependencies:
    subprocess: Runs git with an argument list, never a shell.

Safety:
    Read-only: no command changes the repository.

Example:
    >>> Git(Path(".")).holds("0" * 40)
    False
"""

import subprocess
from pathlib import Path


class GitError(Exception):
    """A git command failed."""


class Git:
    """One repository's read-only questions. Not thread-safe; keeps no state."""

    def __init__(self, repo: Path) -> None:
        """Remember the repository.

        Args:
            repo: The top folder of the working tree.

        Returns:
            None

        Raises:
            None
        """
        self.repo = repo

    def _run(self, *args: str) -> bytes:
        """Run one git command.

        Args:
            *args: git's arguments.

        Returns:
            bytes: What it printed.

        Raises:
            GitError: If git fails or is not installed.
        """
        command = ["git", "-C", str(self.repo), *args]
        try:
            return subprocess.run(  # noqa: S603 - argument list, no shell
                command, capture_output=True, check=True
            ).stdout
        except subprocess.CalledProcessError as exc:
            detail = exc.stderr.decode(errors="replace").strip()
            raise GitError(f"git {args[0]}: {detail or f'exit {exc.returncode}'}") from exc
        except OSError as exc:
            raise GitError(f"git {args[0]}: {exc}") from exc

    def head(self) -> str:
        """Return the commit that is checked out.

        Args:
            None

        Returns:
            str: Its full hash.

        Raises:
            GitError: If git fails.
        """
        return self._run("rev-parse", "HEAD").decode().strip()

    def dirty(self) -> bool:
        """Tell whether the tree has a changed, staged or untracked file.

        The options are spelled out, because a person's git may be set to hide such files,
        and a build may pack them.

        Args:
            None

        Returns:
            bool: False for a clean tree.

        Raises:
            GitError: If git fails.
        """
        seen = ("--untracked-files=normal", "--ignore-submodules=none")
        return bool(self._run("status", "--porcelain", *seen).strip())

    def holds(self, commit: str) -> bool:
        """Tell whether this clone has a commit.

        Args:
            commit: A full hash.

        Returns:
            bool: False when it is not here, such as one of a branch that was deleted.

        Raises:
            None
        """
        try:
            self._run("cat-file", "-e", f"{commit}^{{commit}}")
        except GitError:
            return False
        return True

    def changed(self, old: str, new: str) -> tuple[str, ...]:
        """List the paths whose content or mode differs between two commits.

        Args:
            old: The first commit.
            new: The second commit.

        Returns:
            tuple[str, ...]: The paths, sorted; a renamed file gives both of its names.

        Raises:
            GitError: If git fails.
        """
        out = self._run(
            "diff", "--name-only", "--no-renames", "--no-ext-diff", "-z", old, new, "--"
        )
        return tuple(sorted(p.decode(errors="surrogateescape") for p in out.split(b"\0") if p))

    def read(self, commit: str, path: str) -> bytes:
        """Return a file as it was in a commit.

        Args:
            commit: The commit.
            path: The file, relative to the repository root.

        Returns:
            bytes: Its content.

        Raises:
            GitError: If the commit has no such file.
        """
        return self._run("cat-file", "blob", f"{commit}:{path}")

    def common_folder(self) -> Path:
        """Return the folder that every worktree of this clone shares.

        Args:
            None

        Returns:
            Path: git's common folder, absolute.

        Raises:
            GitError: If git fails.
        """
        out = self._run("rev-parse", "--path-format=absolute", "--git-common-dir")
        return Path(out.decode().strip())
