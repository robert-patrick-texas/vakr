# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Map the files changed since a base ref to the test files that cover them.

Between releases, a developer wants the tests for what they changed, not the
whole suite. This module maps the changed files that ``testrun`` gets from
git to test files. The rule is coarse on purpose: a missed test is worse than a slow
run, so every branch either selects every test that can depend on the file
or runs every test.

1. A deleted or renamed file runs every test.
2. A file inside a tool folder (``tool-folders``, such as ``tools/*``) selects
   the tool's own tests, and every test file elsewhere that names the changed
   file or any of the tool's modules.
3. A test file outside the tool folders selects itself.
4. A document (``documents``, such as ``docs/**`` or ``*.md``) selects the
   test files that name it.
5. Any other file runs every test: source code, test helpers, packaging, and
   configuration.

In rules 2 and 4, a module that is not a test and names the file widens the
run: one in another tool folder adds that tool's tests, and any other one
runs every test. Last, if a file outside the selection names a selected test
file (it imports it), every test runs. Names are searched as plain text in
every Python file of the trees, as whole words: no letter, digit or
underscore may touch them. A file that cannot be read runs every test.
The ``always`` test files run on every change.

Dependencies:
    re, pathlib: Find names as whole words in the files of the trees.

Safety:
    Read-only: files are read, never run.

Example:
    $ python tools/testrun/testrun.py --changed --base origin/main
"""

import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

SKIPPED = frozenset({"__pycache__", "node_modules", "_site"})
WORD = rb"[A-Za-z0-9_]"  # a name counts only where no such character touches it


def _pattern(names: set[str]) -> re.Pattern[bytes]:
    """Build one search for any of ``names`` as a whole word.

    ``test_a`` must not match inside ``latest_a``, but must match in
    ``import test_a`` and ``tools/a/test_a.py``.

    Args:
        names: File names and module names.

    Returns:
        re.Pattern[bytes]: The compiled search.

    Raises:
        None
    """
    alternatives = b"|".join(re.escape(name.encode()) for name in sorted(names))
    return re.compile(rb"(?<!" + WORD + rb")(?:" + alternatives + rb")(?!" + WORD + rb")")


@dataclass(frozen=True)
class Rules:
    """Project values for changed-area runs. Immutable.

    Attributes:
        base: Git ref the working tree is compared with.
        trees: Folders whose Python files are searched for names.
        tools: Patterns of self-contained tool folders with their own tests.
        documents: Patterns of files that no code runs, such as documents.
        always: Test files that run on every change.
    """

    base: str
    trees: tuple[str, ...]
    tools: tuple[str, ...] = ()
    documents: tuple[str, ...] = ()
    always: tuple[str, ...] = ()


@dataclass(frozen=True)
class Selection:
    """What a changed-area run runs. Immutable.

    Attributes:
        tests: Test files to run, sorted; empty when ``everything`` is set.
        everything: True when every test runs.
        reason: One line saying why, for the run's log.
    """

    tests: tuple[str, ...]
    everything: bool
    reason: str


def python_texts(repo: Path, trees: tuple[str, ...]) -> dict[str, bytes]:
    """Read every Python file under ``trees`` as bytes, so no encoding can fail.

    Args:
        repo: The repository root.
        trees: Folders relative to ``repo``.

    Returns:
        dict[str, bytes]: Repository-relative path to content.

    Raises:
        OSError: If a file cannot be read.
    """
    texts: dict[str, bytes] = {}
    for tree in trees:
        for path in (repo / tree).rglob("*.py"):
            rel = path.relative_to(repo)
            if not any(part.startswith(".") or part in SKIPPED for part in rel.parts[:-1]):
                texts[rel.as_posix()] = path.read_bytes()
    return texts


def _matches(path: str, patterns: tuple[str, ...]) -> bool:
    """Tell whether a repository path matches any glob pattern (``**`` allowed).

    Args:
        path: Path relative to the repository root.
        patterns: Glob patterns relative to the repository root.

    Returns:
        bool: True on the first match.

    Raises:
        None
    """
    return any(PurePosixPath(path).full_match(pattern) for pattern in patterns)


def _is_test(path: str) -> bool:
    """Tell whether pytest collects a file by its default name patterns.

    Args:
        path: A repository path.

    Returns:
        bool: True for ``test_*.py`` and ``*_test.py``.

    Raises:
        None
    """
    name = PurePosixPath(path).name
    return name.endswith(".py") and (name.startswith("test_") or name.endswith("_test.py"))


def _tool_of(path: str, patterns: tuple[str, ...]) -> str:
    """Return the tool folder that holds ``path``, or ``""``.

    Args:
        path: A repository path.
        patterns: Patterns of tool folders, such as ``tools/*``.

    Returns:
        str: The folder, such as ``tools/fieldkit``, or ``""``.

    Raises:
        None
    """
    parents = PurePosixPath(path).parents
    return next((p.as_posix() for p in parents if p.parts and _matches(p.as_posix(), patterns)), "")


def _namers(
    names: set[str], skip: str, changed: str, rules: Rules, texts: dict[str, bytes]
) -> set[str] | str:
    """Select what names the given names, or say why every test must run.

    Args:
        names: File names and module names to look for.
        skip: A tool folder whose own files are left out (``""`` for none).
        changed: The changed file, for the reason.
        rules: The tool folders.
        texts: Every Python file of the trees.

    Returns:
        set[str] | str: Test files to run, or the reason to run every test.

    Raises:
        None
    """
    chosen: set[str] = set()
    search = _pattern(names)
    for file, text in texts.items():
        if skip and file.startswith(f"{skip}/"):
            continue
        if not search.search(text):
            continue
        if _is_test(file):
            chosen.add(file)
        elif tool := _tool_of(file, rules.tools):
            chosen |= {f for f in texts if _is_test(f) and f.startswith(f"{tool}/")}
        else:
            return f"{file} names {changed}"
    return chosen


def _one(path: str, rules: Rules, texts: dict[str, bytes]) -> set[str] | str:
    """Apply rules 2 to 5 to one changed file.

    Args:
        path: The changed file, relative to the repository root.
        rules: Project values.
        texts: Every Python file of the trees.

    Returns:
        set[str] | str: Test files to run, or the reason to run every test.

    Raises:
        None
    """
    if tool := _tool_of(path, rules.tools):
        mine = [f for f in texts if f.startswith(f"{tool}/")]
        names = {PurePosixPath(f).stem for f in mine} - {"conftest", "__init__"}
        found = _namers(names | {PurePosixPath(path).name}, tool, path, rules, texts)
        tests = {f for f in mine if _is_test(f)}
        return found if isinstance(found, str) else found | tests
    if _is_test(path) and path in texts:
        return {path}
    if _matches(path, rules.documents):
        return _namers({PurePosixPath(path).name}, "", path, rules, texts)
    return f"{path} changed"


def _imported(chosen: set[str], rules: Rules, texts: dict[str, bytes]) -> str:
    """Find a file outside the selection that names (imports) a selected test.

    Args:
        chosen: The selected test files.
        rules: The tool folders.
        texts: Every Python file of the trees.

    Returns:
        str: The reason to run every test, or ``""``.

    Raises:
        None
    """
    for test in sorted(chosen):
        search = _pattern({PurePosixPath(test).stem})
        own = _tool_of(test, rules.tools) or test
        for file, text in texts.items():
            outside = file != own and not file.startswith(f"{own}/")
            if outside and file not in chosen and search.search(text):
                return f"{file} imports {test}"
    return ""


def select(repo: Path, rules: Rules, present: set[str], deleted: set[str]) -> Selection:
    """Apply the mapping rules to the changed files.

    Args:
        repo: The repository root.
        rules: Project values.
        present: Changed, added, or untracked files.
        deleted: Deleted files.

    Returns:
        Selection: The test files, or every test with the reason.

    Raises:
        None
    """
    if not present and not deleted:
        return Selection((), everything=False, reason="no file changed")
    if deleted:
        return Selection((), everything=True, reason=f"{min(deleted)} was deleted or renamed")
    try:
        texts = python_texts(repo, rules.trees)
    except OSError as exc:
        return Selection((), everything=True, reason=f"cannot read {exc.filename}")
    chosen: set[str] = set()
    for path in sorted(present):
        found = _one(path, rules, texts)
        if isinstance(found, str):
            return Selection((), everything=True, reason=found)
        chosen |= found
    if reason := _imported(chosen, rules, texts):
        return Selection((), everything=True, reason=reason)
    chosen |= {f for f in texts if _is_test(f) and _matches(f, rules.always)}
    reason = f"changed files: {len(present)}; test files selected: {len(chosen)}"
    return Selection(tuple(sorted(chosen)), everything=False, reason=reason)
