# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Tests of the decision after a failure: what makes a test due, and what clears it (QG-016, E.93).

A failure must stay until the same test passes at the size that failed. A smaller run
cannot find again what the larger one found, so its pass must not hide the failure.

Dependencies:
    pytest: The ``lab`` fixture comes from ``conftest.py``.

Safety:
    Offline; writes only beneath ``tmp_path``.

Example:
    $ uv run pytest tools/longtests/test_longtests_failures.py
"""

from typing import Any


def test_qg016_a_later_failure_with_the_same_code_makes_it_due(lab: Any) -> None:
    """The same code passed and then failed: run it again. Another code's failure says nothing.

    Args:
        lab: The repository.

    Returns:
        None

    Raises:
        None
    """
    for test in ("pair", "disk"):
        lab.ran(test, lab.first)
    broken = lab.commit({"copy/a.py": "broken"})
    lab.ran("pair", broken, "fail")
    lab.commit({"copy/a.py": "1"})
    assert lab.dues() == {}
    lab.ran("pair", lab.commit({"pages/a.py": "3"}), "fail")
    assert lab.dues() == {"pair": "release"}
    assert "It failed 2 h ago (release)" in lab.verdict("pair").reason
    assert lab.verdict("pair").reason.endswith("and did not pass at that size since: x.log")
    lab.ran("pair", lab.git.head())
    assert lab.dues() == {}


def test_qg016_only_the_size_that_failed_clears_a_failure(lab: Any) -> None:
    """The night's run failed, and a pass of the release's size does not hide it.

    Args:
        lab: The repository.

    Returns:
        None

    Raises:
        None
    """
    lab.ran("disk", lab.first)
    lab.ran("pair", lab.first)
    lab.ran("pair", lab.first, "fail", size="night")
    assert lab.dues() == {"pair": "night"}
    lab.ran("pair", lab.first)
    assert lab.dues() == lab.dues("quick") == {"pair": "night"}
    assert "It failed 2 h ago (night)" in lab.verdict("pair").reason
    lab.ran("pair", lab.commit({"pages/a.py": "2"}), size="night")
    assert lab.dues() == {}


def test_qg016_a_change_does_not_clear_a_failure_of_a_larger_size(lab: Any) -> None:
    """The night failed, then a path of the test changed, then the release's size passed.

    Nothing of this ran the night's size again, and only that size finds its fault.

    Args:
        lab: The repository.

    Returns:
        None

    Raises:
        None
    """
    lab.ran("disk", lab.first)
    lab.ran("pair", lab.first)
    lab.ran("pair", lab.first, "fail", size="night")
    changed = lab.commit({"copy/a.py": "2"})
    assert lab.dues() == {"pair": "night"}
    lab.ran("pair", changed)
    assert lab.dues() == lab.dues("quick") == {"pair": "night"}
    lab.ran("pair", changed, size="night")
    assert lab.dues() == {}


def test_qg016_a_failure_is_not_forgotten_after_many_passes(lab: Any) -> None:
    """Every failure is looked at, however many smaller runs passed since.

    Args:
        lab: The repository.

    Returns:
        None

    Raises:
        None
    """
    lab.ran("pair", lab.first, "fail", size="night")
    for _ in range(25):
        lab.ran("pair", lab.first)
    assert lab.verdict("pair").size == "night"


def test_qg016_a_failure_of_a_package_that_was_put_back_says_nothing(lab: Any) -> None:
    """The quick run failed for a new package; while it ships the test is due, and then not.

    Args:
        lab: The repository.

    Returns:
        None

    Raises:
        None
    """
    for test in ("pair", "disk"):
        lab.ran(test, lab.first)
    lab.ran("pair", lab.commit({"app.lock": "ships one 2\ntests two 1\n"}), "fail", size="quick")
    assert lab.dues() == {"pair": "quick"}
    lab.commit({"app.lock": "ships one 1\ntests two 2\n"})
    assert lab.dues() == {}


def test_qg016_a_size_that_is_gone_counts_as_the_one_asked_for(lab: Any) -> None:
    """A failure on the record stays one after the sizes of the file changed.

    Args:
        lab: The repository.

    Returns:
        None

    Raises:
        None
    """
    lab.ran("pair", lab.first, "fail", size="huge")
    lab.ran("pair", lab.first, size="quick")
    assert lab.verdict("pair").size == "release"
    lab.ran("pair", lab.first)
    assert lab.verdict("pair").size == ""
