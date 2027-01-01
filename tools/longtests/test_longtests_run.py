# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Tests of running long tests: what goes on the record, and what never does (QG-016, E.93).

The commands are real shell lines in a small repository, so exit codes, logs, process
groups and signals are those of a real run.

Dependencies:
    pytest: The ``lab`` fixture comes from ``conftest.py``.

Safety:
    Offline; writes only beneath ``tmp_path``. Signals go to the processes of a test alone.

Example:
    $ uv run pytest tools/longtests/test_longtests_run.py
"""

import hashlib
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import longtests
import pytest
from longtests_record import read

TOOL = Path(longtests.__file__)
SLOW = """command = ["sh", "-c", "(trap 'sleep 0.5; echo removed; exit' TERM; echo up; \
while :; do sleep 0.1; done) & wait"]"""
"""The shell ends at once, as make does, and the script under it still cleans up."""


def call(lab: Any, *args: str) -> int:
    """Call the tool in the lab.

    Args:
        lab: The repository.
        *args: Its arguments.

    Returns:
        int: Its exit status.

    Raises:
        None
    """
    where = ["--config", str(lab.root / "longtests.toml"), "--root", str(lab.root)]
    return longtests.main([*where, *args])


@pytest.fixture(autouse=True)
def _signals() -> Any:
    """Give the signals back to pytest after a run took them.

    Args:
        None

    Yields:
        None

    Raises:
        None
    """
    before = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)}
    yield
    for number, handler in before.items():
        signal.signal(number, handler)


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
    assert call(lab, "due") == 1
    last = capfd.readouterr().out.splitlines()[-1]
    assert last == "longtests: due: pair (release), disk (release). Run: make long-run"
    assert call(lab, "run") == 0
    runs, bad = read(lab.record)
    assert bad == 0
    assert {(r.test, r.size, r.commit, r.result) for r in runs} == {
        ("pair", "release", lab.first, "pass"),
        ("disk", "release", lab.first, "pass"),
    }
    assert {r.package for r in runs} == {hashlib.sha256(b"1").hexdigest()}
    pair = next(r for r in runs if r.test == "pair")
    package = lab.root / "out/pkg/app_1.deb"
    assert Path(pair.log).read_text(encoding="utf-8") == f"pair release {package}\n"
    assert call(lab, "due") == 0
    assert capfd.readouterr().out.endswith(f"no long test is due at {lab.first[:12]}\n")
    assert call(lab, "run") == 0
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
    assert call(lab, "run", "--all", "--size", "night") == 1
    runs = {r.test: r for r in read(lab.record)[0]}
    assert (runs["pair"].result, runs["pair"].size) == ("fail", "night")
    assert (runs["disk"].result, runs["disk"].size) == ("pass", "release")
    out = capfd.readouterr().out
    assert "FAIL: pair (night)" in out
    assert "exit 3" in out
    assert "    pair night " in out
    assert call(lab, "due") == 1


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
    assert call(lab, "run") == 2
    assert "the tree has changes" in capfd.readouterr().err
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
    assert call(lab, "run") == 1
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
    assert call(lab, "run") == 0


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
    assert call(lab, "run") == 2
    err = capfd.readouterr().err
    assert "build failed (exit 1)" in err
    assert "core/a.py" in err
    assert not lab.record.exists()


def test_qg016_a_test_without_its_file_says_what_to_set(
    lab: Any, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    """The others run, the run is no success, and the variable then lets it run.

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
    assert call(lab, "run") == 1
    assert "disk cannot run: set LAB_OTHER to the other package" in capfd.readouterr().out
    assert {r.test for r in read(lab.record)[0]} == {"pair"}
    monkeypatch.setenv("LAB_OTHER", str(lab.root / "absent"))
    assert call(lab, "run") == 1
    assert "LAB_OTHER names no file" in capfd.readouterr().out
    monkeypatch.setenv("LAB_OTHER", str(lab.root / "copy/a.py"))
    assert call(lab, "run") == 0
    log = next(r.log for r in read(lab.record)[0] if r.test == "disk")
    assert Path(log).read_text(encoding="utf-8") == "1got\n"


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGINT])
def test_qg016_a_stop_waits_until_the_test_removed_what_it_made(
    lab: Any, number: signal.Signals
) -> None:
    """A stop reaches the test's whole group, its clean-up ends, and nothing is recorded.

    Args:
        lab: The repository.
        number: The signal that the tool gets.

    Returns:
        None

    Raises:
        None
    """
    text = (lab.root / "longtests.toml").read_text(encoding="utf-8")
    line = next(x for x in text.splitlines() if "echo disk;" in x)
    lab.commit({"longtests.toml": text.replace(line, SLOW)})
    lab.ran("pair", lab.git.head())
    config = str(lab.root / "longtests.toml")
    tool = subprocess.Popen(  # noqa: S603 - this tool, no shell
        [sys.executable, str(TOOL), "--config", config, "--root", str(lab.root), "run"],
        stdout=subprocess.PIPE, env=os.environ, text=True,
    )  # fmt: skip
    logs = lab.root / "out/logs"
    end = time.monotonic() + 20
    while not any("up" in p.read_text("utf-8") for p in logs.glob("*-disk.log")):
        assert time.monotonic() < end, "the test did not start"
        time.sleep(0.05)
    tool.send_signal(number)
    out, _ = tool.communicate(timeout=20)
    assert tool.returncode == 128 + number
    lines = next(logs.glob("*-disk.log")).read_text(encoding="utf-8").splitlines()
    assert (lines[0], lines[-1]) == ("up", "removed")  # some shells name the killed sleep between
    assert "stop: disk; they remove what they made" in out
    assert [r.test for r in read(lab.record)[0]] == ["pair"]
