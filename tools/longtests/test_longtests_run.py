# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Tests of running long tests: what goes on the record, and what never does (QG-016, E.93).

The commands are real shell lines in a small repository, so exit codes and logs are those
of a real run. ``test_longtests_stop.py`` has the signals.

Dependencies:
    pytest: The ``lab`` fixture comes from ``conftest.py``.

Safety:
    Offline; writes only beneath ``tmp_path``.

Example:
    $ uv run pytest tools/longtests/test_longtests_run.py
"""

import hashlib
from pathlib import Path
from typing import Any

import pytest
from longtests_record import read


def test_qg016_a_run_writes_the_record_and_then_nothing_is_due(
    lab: Any, capfd: pytest.CaptureFixture[str]
) -> None:
    """``run`` takes what is due, builds from the commit, and records all that E.93 lists.

    Args:
        lab: The repository.
        capfd: What the tool printed.

    Returns:
        None

    Raises:
        None
    """
    assert lab.call("due") == 1
    last = capfd.readouterr().out.splitlines()[-1]
    assert last == "longtests: due: pair (release), disk (release). Run: make long-run"
    assert lab.call("run") == 0
    runs, bad = read(lab.record)
    assert bad == 0
    assert {(r.test, r.size, r.commit, r.result) for r in runs} == {
        ("pair", "release", lab.first, "pass"),
        ("disk", "release", lab.first, "pass"),
    }
    assert {r.package for r in runs} == {hashlib.sha256(b"1").hexdigest()}
    pair = next(r for r in runs if r.test == "pair")
    config = lab.config()
    assert pair.command == config.recipe(config.tests["pair"])
    assert pair.command.startswith("unset LAB_*; sh -c mkdir -p {work}/pkg && cp core/a.py ")
    assert pair.command.endswith("; sh -c echo pair {size} {package}; exit $(cat pair.exit)")
    package = lab.root / "out/pkg/app_1.deb"
    assert Path(pair.log).read_text(encoding="utf-8") == f"pair release {package}\n"
    assert lab.call("due") == 0
    assert capfd.readouterr().out.endswith(f"no long test is due at {lab.first[:12]}\n")
    assert lab.call("run") == 0
    assert len(read(lab.record)[0]) == 2


def test_qg016_a_failed_test_is_recorded_and_the_others_still_run(
    lab: Any, capfd: pytest.CaptureFixture[str]
) -> None:
    """One failure makes the run fail; the record and the output say which one, and where.

    Args:
        lab: The repository.
        capfd: What the tool printed.

    Returns:
        None

    Raises:
        None
    """
    lab.commit({"pair.exit": "3"})
    assert lab.call("run", "--all", "--size", "night") == 1
    runs = {r.test: r for r in read(lab.record)[0]}
    assert (runs["pair"].result, runs["pair"].size) == ("fail", "night")
    assert (runs["disk"].result, runs["disk"].size) == ("pass", "release")
    out = capfd.readouterr().out
    assert "FAIL: pair (night)" in out
    assert "exit 3" in out
    assert "    pair night " in out
    assert lab.call("due") == 1


def test_qg016_a_tree_with_changes_does_not_run(
    lab: Any, capfd: pytest.CaptureFixture[str]
) -> None:
    """The record names a commit, so what runs must be that commit.

    Args:
        lab: The repository.
        capfd: What the tool printed.

    Returns:
        None

    Raises:
        None
    """
    (lab.root / "new.txt").write_text("x", encoding="utf-8")
    assert lab.call("run") == 2
    assert "the tree has changes" in capfd.readouterr().err
    assert not lab.record.exists()


def test_qg016_a_file_that_git_was_told_to_hide_is_a_change(lab: Any) -> None:
    """A build may pack a new file, whatever a person's ``git status`` shows.

    Args:
        lab: The repository.

    Returns:
        None

    Raises:
        None
    """
    lab.checkout("-b", "side")
    with (lab.root / ".git/config").open("a", encoding="utf-8") as handle:
        handle.write("[status]\n\tshowUntrackedFiles = no\n")
    assert not lab.git.dirty()
    (lab.root / "core/b.py").write_text("x", encoding="utf-8")
    assert lab.git.dirty()


def test_qg016_a_tree_that_changed_during_the_build_runs_nothing(
    lab: Any, capfd: pytest.CaptureFixture[str]
) -> None:
    """The package may hold the change, so no test starts.

    Args:
        lab: The repository.
        capfd: What the tool printed.

    Returns:
        None

    Raises:
        None
    """
    text = (lab.root / "longtests.toml").read_text(encoding="utf-8")
    lab.commit({"longtests.toml": text.replace("mkdir -p {work}/pkg &&", "echo 2 > core/a.py;")})
    (lab.root / "out/pkg").mkdir(parents=True)
    assert lab.call("run") == 2
    assert "the tree changed while the package was built" in capfd.readouterr().err
    assert not lab.record.exists()


def test_qg016_a_pass_is_not_counted_when_the_tree_changed_meanwhile(
    lab: Any, capfd: pytest.CaptureFixture[str]
) -> None:
    """A file that appears during the run may have been part of it.

    Args:
        lab: The repository.
        capfd: What the tool printed.

    Returns:
        None

    Raises:
        None
    """
    text = (lab.root / "longtests.toml").read_text(encoding="utf-8")
    lab.commit({"longtests.toml": text.replace("echo disk;", "echo x > stray;")})
    assert lab.call("run") == 1
    assert "NOT COUNTED: disk" in capfd.readouterr().out
    assert "disk" not in {r.test for r in read(lab.record)[0]}


def test_qg016_settings_of_a_person_do_not_reach_a_test(
    lab: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A setting that makes a test smaller must not stand behind a recorded pass.

    Args:
        lab: The repository; its test ``disk`` fails when ``LAB_SMALL`` is set.
        monkeypatch: Sets the variable.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setenv("LAB_SMALL", "1")
    assert lab.call("run") == 0


def test_qg016_a_build_that_fails_runs_nothing(lab: Any, capfd: pytest.CaptureFixture[str]) -> None:
    """No package, no test, and the log's end is shown.

    Args:
        lab: The repository.
        capfd: What the tool printed.

    Returns:
        None

    Raises:
        None
    """
    lab.commit({"core/a.py": None})
    assert lab.call("run") == 2
    err = capfd.readouterr().err
    assert "build failed (exit 1)" in err
    assert "core/a.py" in err
    assert not lab.record.exists()


def test_qg016_a_test_without_its_file_says_what_to_set(
    lab: Any, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    """The others run, the run is no success, and the variable then lets it run.

    A file that a command gets never comes from the environment: the record would not say so.

    Args:
        lab: The repository.
        monkeypatch: Sets the variable.
        capfd: What the tool printed.

    Returns:
        None

    Raises:
        None
    """
    text = (lab.root / "longtests.toml").read_text(encoding="utf-8")
    text = text.replace("echo disk;", "cat {LAB_OTHER} {FETCHED};")
    lab.commit(
        {
            "longtests.toml": f"""{text}
[needs.LAB_OTHER]
what = "the other package"
[needs.FETCHED]
what = "the release before"
fetch = ["sh", "-c", "mkdir -p {{work}}/old && echo got > {{work}}/old/b.deb"]
file = "{{work}}/old/*.deb"
""".replace("{{", "{").replace("}}", "}")
        }
    )
    assert lab.call("run") == 1
    assert "disk cannot run: set LAB_OTHER to the other package" in capfd.readouterr().out
    assert {r.test for r in read(lab.record)[0]} == {"pair"}
    monkeypatch.setenv("FETCHED", str(lab.root / "pages/a.py"))
    monkeypatch.setenv("LAB_OTHER", str(lab.root / "absent"))
    assert lab.call("run") == 1
    assert "LAB_OTHER names no file" in capfd.readouterr().out
    monkeypatch.setenv("LAB_OTHER", str(lab.root / "copy/a.py"))
    assert lab.call("run") == 0
    log = next(r.log for r in read(lab.record)[0] if r.test == "disk")
    assert Path(log).read_text(encoding="utf-8") == "1got\n"
