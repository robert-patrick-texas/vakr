"""Tests of checks in the two-position harness that no fault may pass (MPOS-T01 to T12, E.91).

They run the real shell functions, with an ``on`` that answers in place of a node. So they need
no Docker, and say what a check makes of a node whose pulls stopped, whose probe fails, or of a
test that is not there.

Dependencies:
    pytest: The test runner.
    bash, python3: What the harness's checks are written in.

Example:
    $ uv run pytest tests/system/mpos/test_mpos_checks.py
"""

import json
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[3]
PARTS = ("packaging/container/testlib.sh", *(
    f"tests/system/mpos/{name}.sh" for name in ("lib", "phases", "retire", "promote")))  # fmt: skip
SETUP = 'on() { [ -n "$SAID" ] && printf "%s\\n" "$SAID"; }; quiet=70'


def harness(script: str, said: str = "") -> subprocess.CompletedProcess[str]:
    """Run a few lines of bash with the harness's functions.

    Args:
        script: The lines.
        said: What a command on a node prints. With nothing to print, the command fails.

    Returns:
        subprocess.CompletedProcess[str]: What the lines printed, and their status.

    Raises:
        None
    """
    sourced = "; ".join(f". {part}" for part in PARTS)
    return subprocess.run(  # noqa: S603 - a fixed command
        ["/bin/bash", "-c", f"set -uo pipefail; {sourced}; {SETUP}; {script}"],
        cwd=REPO, env={"PATH": "/usr/bin:/bin", "SAID": said}, check=False,
        capture_output=True, text=True, timeout=60)  # fmt: skip


def pull_record(**changed: Any) -> str:
    """Return a node's observation pull record after two good pulls: 42 succeeded, 7 failed.

    Args:
        **changed: ``ok``, ``failed``, ``error``, ``gaps`` or ``age_s``, the age of the newest
            observation.

    Returns:
        str: The record as the collector writes it.

    Raises:
        None
    """
    newest = datetime.now(UTC) - timedelta(seconds=changed.get("age_s", 35))
    source = {"gaps": changed.get("gaps", 0), "newest_ts": newest.isoformat()}
    pulls = {"ok": changed.get("ok", 42), "failed": changed.get("failed", 7)}
    return json.dumps(
        {"last_error": changed.get("error"), "sources": {"c": source}, "pulls": pulls}
    )


@pytest.mark.parametrize(
    ("changed", "pulled", "clean"),
    [
        ({}, True, True),
        ({"ok": 40, "age_s": 75}, False, True),  # the loop stopped without a word
        ({"ok": 41}, False, True),  # it stopped after one more pull
        ({"age_s": 75}, False, True),  # it goes on, and brings nothing new
        ({"failed": 8}, True, False),  # one failed in between, and the next was good again
        ({"error": "refused", "failed": 8}, True, False),
        ({"gaps": 1}, True, False),
    ],
)
def test_mpos_t02_two_more_pulls_came_and_did_nothing_wrong(
    changed: dict[str, Any], pulled: bool, clean: bool
) -> None:
    """E.91 #3: pulls that stop after the backfill fail MPOS-T02, as one that goes wrong does.

    Args:
        changed: What the record says after the hold; before it 40 pulls were good and 7 failed.
        pulled: Whether two more pulls came and brought what is new.
        clean: Whether none went wrong.

    Returns:
        None

    Raises:
        None
    """
    said = pull_record(**changed)
    assert (harness('pulled_on west "40 7"', said).returncode == 0) is pulled
    assert (harness('replication_clean west "40 7"', said).returncode == 0) is clean


def test_mpos_t02_a_record_that_can_not_be_read_is_no_pass() -> None:
    """E.91 #3: with no record before or after the hold, both checks fail.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert harness("pulls_of west", pull_record()).stdout == "42 7\n"
    for check in ("pulled_on", "replication_clean"):
        assert harness(f'{check} west ""', pull_record()).returncode != 0
        assert harness(f'{check} west "40 7"').returncode != 0


def test_e91_no_answer_is_not_no_polls() -> None:
    """E.91 #9: a probe that fails gives no number of polls, so "west polled nothing" fails.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    script = 'check "west polled nothing" test "$(polls_of c1)" -eq 0'
    assert harness(script, "obs_if\tc1\t4\t4").stdout == "PASS  west polled nothing\n"
    assert harness(script, "obs_poll\tc1\t3\t3").stdout == "FAIL  west polled nothing\n"
    assert harness(script).stdout == "FAIL  west polled nothing\n"


def test_mpos_t05_a_node_that_gives_no_answer_reports_no_end_of_the_conflict() -> None:
    """MPOS-T05: "no longer reports two primaries" and "the resync is done" need an answer.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    clear = 'health_clear_of west "two primaries"'
    assert harness(clear, "VAKR OK - 30 checks").returncode == 0
    assert harness(clear, "VAKR CRITICAL - replication: two primaries").returncode != 0
    assert harness(clear, "Error response from daemon: no such container").returncode != 0
    assert harness(clear).returncode != 0
    assert harness("no_resync_pending", "anything").returncode == 0
    assert harness("no_resync_pending").returncode != 0


def test_e91_a_test_that_is_not_there_fails() -> None:
    """E.91 #1: a group whose test has another name does not pass without it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    ran = harness("there() { pass ran; }; run_tests there gone; finish side")
    assert ran.returncode == 1
    assert "PASS  ran\nFAIL  the test gone is there\n" in ran.stdout


def test_e91_each_group_runs_tests_that_are_there() -> None:
    """E.91 #1: each test that ``run.sh`` names is in one of the harness's parts.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    folder = REPO / "tests/system/mpos"
    parts = "".join(path.read_text(encoding="utf-8") for path in folder.glob("*.sh"))
    lines = [line.split("run_tests ", 1)[1] for line in parts.splitlines()
             if "run_tests mpos_" in line]  # fmt: skip
    named = [word for line in lines for word in line.split(";;")[0].split()]
    assert len(named) == len(set(named)) == 11
    assert [name for name in named if f"\n{name}() {{\n" not in parts] == []
