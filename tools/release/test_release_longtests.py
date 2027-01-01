# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Tests of the release's check for long tests that are due (QG-016, Appendix E.93).

Real ``sh`` commands stand in for longtests, so the exit codes are real; ``git`` and
``gh`` are faked. The long tests themselves never run here.

Dependencies:
    pytest: Test runner; ``fake_runner`` comes from ``conftest.py``.
    release, release_longtests, release_config: Modules under test.

Safety:
    Offline: the only real commands are ``sh -c`` one-liners.

Example:
    $ uv run pytest tools/release/test_release_longtests.py
"""

from pathlib import Path
from typing import Any

import pytest
import release
from release_config import EXAMPLE, ConfigError, ReleaseConfig
from release_longtests import long_tests_done
from release_version import ReleaseVersion

NAME = "no long test is due"
DONE = ["sh", "-c", "echo 'pair: not due'; echo 'longtests: no long test is due at 1a2b'"]
DUE = ["sh", "-c", "echo 'longtests: due: pair (release). Run: make long-run'; exit 1"]
GREEN = {"check_runs": [{"name": "gates", "status": "completed", "conclusion": "success"}]}


def test_qg016_the_last_line_says_what_is_due(tmp_path: Path, fake_runner: Any) -> None:
    """Exit 0 passes; any other exit and a missing command stop the release.

    Args:
        tmp_path: Working directory for the runner.
        fake_runner: ``FakeRunner`` class.

    Returns:
        None

    Raises:
        AssertionError: If an outcome differs.
    """
    runner = fake_runner(tmp_path, {})
    done = long_tests_done(runner, DONE)
    assert (done.ok, done.detail) == (True, "longtests: no long test is due at 1a2b")
    due = long_tests_done(runner, DUE)
    assert not due.ok
    assert due.detail == "longtests: due: pair (release). Run: make long-run (exit 1)"
    broken = long_tests_done(runner, ["sh", "-c", "echo 'longtests: bad map' >&2; exit 2"])
    assert (broken.ok, broken.detail) == (False, "longtests: bad map (exit 2)")
    missing = long_tests_done(runner, ["no-such-long-tests"])
    assert (missing.ok, missing.detail) == (False, "command not found: no-such-long-tests")


@pytest.mark.parametrize(("command", "ok"), [(DONE, True), (DUE, False)])
def test_qg016_preflight_stops_while_a_long_test_is_due(
    tmp_path: Path, fake_runner: Any, command: list[str], ok: bool
) -> None:
    """The check is part of preflight when the key is set, and absent when it is not.

    Args:
        tmp_path: Repository root (no files needed; missing ones are tolerated).
        fake_runner: ``FakeRunner`` class.
        command: The configured ``long_tests_check``.
        ok: Expected outcome.

    Returns:
        None

    Raises:
        AssertionError: If the check is missing or misjudged.
    """
    runner = fake_runner(tmp_path, {("git",): "", ("gh", "api"): GREEN})
    version = ReleaseVersion.parse("1.2.3")
    cfg = ReleaseConfig.from_mapping({**EXAMPLE, "long_tests_check": command}, tmp_path)
    found = {o.name: o.ok for o in release.preflight(cfg, runner, version, {})}
    assert found[NAME] is ok
    plain = ReleaseConfig.from_mapping(EXAMPLE, tmp_path)
    assert plain.long_tests_check == ()
    assert NAME not in {o.name for o in release.preflight(plain, runner, version, {})}


def test_qg016_the_key_is_typed_and_vakr_sets_it() -> None:
    """A string in place of a list is refused, and vakr's own file asks longtests.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If a bad value is accepted or vakr's file drops the check.
    """
    with pytest.raises(ConfigError, match="long_tests_check must be a list"):
        ReleaseConfig.from_mapping({**EXAMPLE, "long_tests_check": "make long-due"}, Path("/r"))
    here = Path(release.__file__).resolve().parent
    cfg = release.load_config(here / "release.toml", here.parents[1])
    assert cfg.long_tests_check == ("uv", "run", "tools/longtests/longtests.py", "due")
    assert (here.parents[1] / cfg.long_tests_check[2]).is_file()
