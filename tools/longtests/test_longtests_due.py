# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Tests of the decision: which long test is due after which change (QG-016, E.93).

Each test makes real commits in a small repository and puts runs on its record. The
faults that matter here are the silent ones: a change that should make a test due and
does not.

Dependencies:
    pytest: The ``lab`` fixture comes from ``conftest.py``.

Safety:
    Offline; writes only beneath ``tmp_path``.

Example:
    $ uv run pytest tools/longtests/test_longtests_due.py
"""

from datetime import UTC, datetime
from typing import Any

import pytest
from longtests_due import Judge
from longtests_record import read

NOW = datetime(2027, 1, 1, 3, 0, tzinfo=UTC)


def dues(lab: Any, size: str = "release") -> dict[str, str]:
    """Judge both tests of the lab against its ``HEAD``.

    Args:
        lab: The repository.
        size: The size asked for.

    Returns:
        dict[str, str]: The size that each due test must run at.

    Raises:
        None
    """
    config = lab.config()
    judge = Judge(config, lab.git, read(lab.record)[0], lab.git.head())
    found = {n: judge.verdict(t, size, NOW).size for n, t in config.tests.items()}
    return {name: due for name, due in found.items() if due}


def reason(lab: Any, test: str) -> str:
    """Return the reason for one test.

    Args:
        lab: The repository.
        test: The test.

    Returns:
        str: The sentences.

    Raises:
        None
    """
    config = lab.config()
    judge = Judge(config, lab.git, read(lab.record)[0], lab.git.head())
    return judge.verdict(config.tests[test], "release", NOW).reason


def passed(lab: Any) -> None:
    """Put a pass of both tests at ``HEAD`` on the record.

    Args:
        lab: The repository.

    Returns:
        None

    Raises:
        None
    """
    for test in ("pair", "disk"):
        lab.ran(test, lab.git.head())


def test_qg016_a_new_clone_has_no_record_so_everything_is_due(lab: Any) -> None:
    """No record: every test is due at the size asked for.

    Args:
        lab: The repository.

    Returns:
        None

    Raises:
        None
    """
    assert dues(lab) == {"pair": "release", "disk": "release"}
    assert reason(lab, "pair") == "No pass is on record for a commit that this clone holds."


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        ({"pages/a.py": "2", "README.md": "x"}, {}),
        ({"copy/a.py": "2"}, {"pair": "release"}),
        ({"core/a.py": "2"}, {"pair": "release", "disk": "release"}),
        ({"new.txt": "x"}, {"pair": "release", "disk": "release"}),
        ({"python.txt": "4"}, {"pair": "quick"}),
        ({"python.txt": "4", "copy/a.py": "2"}, {"pair": "release"}),
        ({"copy/a.py": None, "pages/b.py": "1"}, {"pair": "release"}),
        ({"core/a.py": None, "pages/b.py": "1"}, {"pair": "release", "disk": "release"}),
        ({"app.lock": "ships one 1\ntests two 2\n"}, {}),
        ({"app.lock": "ships one 2\ntests two 1\n"}, {"pair": "quick"}),
        ({"app.lock": "nothing\n"}, {"pair": "release", "disk": "release"}),
        ({"app.lock": None}, {"pair": "release", "disk": "release"}),
        ({"app.toml": "[project]\nname = 'app'\n[tool.lint]\nwidth = 2\n"}, {}),
        ({"app.toml": "[project]\nname = 'b'\n"}, {"pair": "release", "disk": "release"}),
        ({"app.toml": "not toml"}, {"pair": "release", "disk": "release"}),
    ],
    ids=[
        *("pages", "its area", "no area", "a new path", "the quick size is enough", "both sizes"),
        *("moved out of its area", "moved out of no area", "a test package", "a shipped package"),
        *("nothing exported", "no lock file", "a quiet key", "another key", "not readable"),
    ],
)
def test_qg016_what_a_change_makes_due(
    lab: Any, files: dict[str, str | None], expected: dict[str, str]
) -> None:
    """Each kind of change, from a commit where both tests passed.

    Args:
        lab: The repository.
        files: The change.
        expected: The tests that are due, with their sizes.

    Returns:
        None

    Raises:
        None
    """
    passed(lab)
    assert dues(lab) == {}
    lab.commit(files)
    assert dues(lab) == expected


def test_qg016_the_reason_names_the_age_the_commit_and_the_paths(lab: Any) -> None:
    """A person reads why: when it passed, where, and which paths changed.

    Args:
        lab: The repository.

    Returns:
        None

    Raises:
        None
    """
    passed(lab)
    at = f"It passed 2 h ago (release) at {lab.first[:12]}."
    assert reason(lab, "pair") == f"{at} Nothing that belongs to it changed since."
    lab.commit({"copy/a.py": "2", "copy/b.py": "2", "core/a.py": "2"})
    assert reason(lab, "pair") == (
        f"{at} Changed since, of its paths: 3, such as copy/a.py (copying); "
        "core/a.py (the map does not know it)."
    )


def test_qg016_a_pass_counts_for_its_size_and_the_smaller_ones(lab: Any) -> None:
    """A quick pass is no release pass; a night pass is one.

    Args:
        lab: The repository.

    Returns:
        None

    Raises:
        None
    """
    lab.ran("disk", lab.first)
    lab.ran("pair", lab.first, size="quick")
    assert dues(lab) == {"pair": "release"}
    assert dues(lab, "quick") == {}
    lab.ran("pair", lab.first, size="night")
    assert dues(lab) == {}
    assert dues(lab, "night") == {}  # disk has one size, which is enough at night


def test_qg016_a_quick_run_settles_a_shipped_package_and_nothing_more(lab: Any) -> None:
    """After a dependency: a release pass before it and a quick pass after it are enough.

    Args:
        lab: The repository.

    Returns:
        None

    Raises:
        None
    """
    passed(lab)
    newer = lab.commit({"app.lock": "ships one 2\n"})
    lab.ran("pair", newer, size="quick")
    assert dues(lab) == {}
    lab.commit({"copy/a.py": "2"})
    assert dues(lab) == {"pair": "release"}


def test_qg016_a_later_failure_with_the_same_code_makes_it_due(lab: Any) -> None:
    """The same code passed and then failed: run it again. Another code's failure says nothing.

    Args:
        lab: The repository.

    Returns:
        None

    Raises:
        None
    """
    passed(lab)
    broken = lab.commit({"copy/a.py": "broken"})
    lab.ran("pair", broken, "fail")
    lab.commit({"copy/a.py": "1"})
    assert dues(lab) == {}
    lab.ran("pair", lab.commit({"pages/a.py": "3"}), "fail")
    assert dues(lab) == {"pair": "release"}
    assert "It failed 2 h ago (release)" in reason(lab, "pair")
    assert reason(lab, "pair").endswith("with the same code: x.log")
    lab.ran("pair", lab.git.head())
    assert dues(lab) == {}


def test_qg016_a_commit_that_this_clone_lacks_proves_nothing(lab: Any) -> None:
    """A pass elsewhere does not count, and a failure elsewhere does.

    Args:
        lab: The repository.

    Returns:
        None

    Raises:
        None
    """
    lab.ran("pair", "f" * 40)
    lab.ran("disk", lab.first)
    lab.ran("disk", "f" * 40, "fail")
    assert dues(lab) == {"pair": "release", "disk": "release"}


def test_qg016_a_run_on_a_branch_does_not_undo_a_pass_of_main(lab: Any) -> None:
    """The newest pass is of another tree, and an older one is of this tree.

    Args:
        lab: The repository.

    Returns:
        None

    Raises:
        None
    """
    passed(lab)
    lab.checkout("-b", "side")
    lab.ran("pair", lab.commit({"copy/a.py": "side"}))
    assert dues(lab) == {}
    lab.checkout("main")
    assert dues(lab) == {}


def test_qg016_a_line_that_cannot_be_read_voids_what_came_before(lab: Any) -> None:
    """It may have been the failure, so the passes before it prove nothing.

    Args:
        lab: The repository.

    Returns:
        None

    Raises:
        None
    """
    passed(lab)
    with lab.record.open("a", encoding="utf-8") as handle:
        handle.write('{"test": "pair", "result": "fa')
    lab.ran("disk", lab.first)
    assert dues(lab) == {"pair": "release"}
