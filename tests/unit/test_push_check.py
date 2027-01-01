# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Tests of ``make push-check`` and of how CI runs the browser tests (Appendix E.94).

``tests/push-check.sh`` runs make targets side by side. What matters is that
no failure is lost: each target runs to its end, a failed one fails the run,
and a stop reaches every process that a target started, because some of them
own containers. The real script runs here in a small tree of its own, with a
Makefile whose targets end in a known way.

The shards of CI are checked against the workflow file: nobody can run it
before a push.

Dependencies:
    subprocess: Runs the script; needs ``bash`` and ``make``.

Safety:
    Writes only beneath ``tmp_path``. The targets are ``sleep``, ``echo``,
    ``seq`` and ``touch``.

Example:
    $ uv run pytest tests/unit/test_push_check.py
"""

import os
import pty
import re
import shutil
import signal
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
# `make check` runs these tests too: its own flags must not reach the test's make.
ENV = {k: v for k, v in os.environ.items() if k not in {"MAKE", "MAKEFLAGS", "MAKELEVEL", "MFLAGS"}}
MAKEFILE = """
good:
\t@echo fine
bad:
\t@echo the reason; exit 3
early:
\t@echo "FAILED the test"; seq 50; exit 3
late:
\t@sleep 0.5; touch late.done
held:
\t@sh -c 'trap "sleep 0.3; touch cleaned; exit 1" TERM; \\
\ttouch started; while :; do sleep 0.05; done'; true
"""


def _tree(root: Path) -> Path:
    """Copy the script into a tree with the test Makefile.

    Args:
        root: Empty directory.

    Returns:
        Path: The copied script.

    Raises:
        OSError: If a file cannot be written.
    """
    (root / "tests").mkdir()
    (root / "Makefile").write_text(MAKEFILE, encoding="utf-8")
    return Path(shutil.copy(ROOT / "tests/push-check.sh", root / "tests"))


def _run(script: Path, *targets: str) -> subprocess.CompletedProcess[str]:
    """Run the script to its end.

    Args:
        script: The copied script.
        *targets: Make targets.

    Returns:
        subprocess.CompletedProcess[str]: Exit status and output.

    Raises:
        subprocess.TimeoutExpired: If it does not end in 30 seconds.
    """
    return subprocess.run(  # noqa: S603 - the repository's own script
        [str(script), *targets], capture_output=True, text=True, timeout=30, check=False, env=ENV
    )


def test_all_targets_pass(tmp_path: Path) -> None:
    """Each target gets one line with its time and a log of its own; the status is 0.

    Args:
        tmp_path: The tree.

    Returns:
        None

    Raises:
        AssertionError: If a line or a log is missing.
    """
    done = _run(_tree(tmp_path), "good", "late")
    assert done.returncode == 0, done.stdout + done.stderr
    for target in ("good", "late"):
        assert len(re.findall(rf"^push-check: passed: {target} in \d+ s$", done.stdout, re.M)) == 1
    assert re.search(r"^push-check: all passed in \d+ s$", done.stdout, re.MULTILINE)
    assert (tmp_path / "dist/push-check/good.log").read_text(encoding="utf-8") == "fine\n"


def test_one_failure_fails_the_run_and_stops_nothing(tmp_path: Path) -> None:
    """A target that fails first does not end the others, and its reason is printed.

    Args:
        tmp_path: The tree.

    Returns:
        None

    Raises:
        AssertionError: If the failure is lost or hides another result.
    """
    done = _run(_tree(tmp_path), "bad", "late", "good")
    assert done.returncode == 1
    assert re.search(r"^push-check: FAILED: bad in \d+ s \(exit 2\)", done.stdout, re.MULTILINE)
    assert "\nthe reason\n" in done.stdout
    assert "push-check: passed: late" in done.stdout
    assert (tmp_path / "late.done").exists()
    assert done.stdout.splitlines()[-1].startswith("push-check: FAILED in ")
    assert done.stdout.splitlines()[-1].endswith(": bad")


def test_the_lines_that_name_the_failure_come_first(tmp_path: Path) -> None:
    """A test that failed long before the end of the log is named all the same.

    Args:
        tmp_path: The tree.

    Returns:
        None

    Raises:
        AssertionError: If only the end of the log is printed.
    """
    lines = _run(_tree(tmp_path), "early").stdout.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("push-check: FAILED: early"))
    assert lines[start + 1] == "FAILED the test"
    assert "*** [Makefile:" in lines[start + 2]
    assert lines[start + 3] == "..."
    assert "50" in lines[start + 4 :]


def _wait_for(path: Path) -> None:
    """Wait until a file is there.

    Args:
        path: The file.

    Returns:
        None

    Raises:
        AssertionError: If it does not come in 20 seconds.
    """
    deadline = time.monotonic() + 20
    while not path.exists():
        assert time.monotonic() < deadline, f"{path.name} did not come"
        time.sleep(0.02)


def test_a_stop_reaches_every_process_and_waits(tmp_path: Path) -> None:
    """A target that owns something is told to stop, and has cleaned up when the script ends.

    The process that cleans up is no child of make but of the recipe's shell, which a stop
    ends at once.

    Args:
        tmp_path: The tree.

    Returns:
        None

    Raises:
        AssertionError: If a process outlives the script or the status is wrong.
    """
    script = _tree(tmp_path)
    command = [str(script), "held"]
    with subprocess.Popen(command, stdout=subprocess.DEVNULL, env=ENV) as run:  # noqa: S603
        _wait_for(tmp_path / "started")
        run.send_signal(signal.SIGTERM)
        assert run.wait(timeout=20) == 143
        assert (tmp_path / "cleaned").exists()


@pytest.fixture
def hangup() -> Iterator[None]:
    """Give a child the default action for SIGHUP, which ``nohup make check`` takes away.

    Args:
        None

    Yields:
        None

    Raises:
        None
    """
    before = signal.signal(signal.SIGHUP, signal.SIG_DFL)
    yield
    signal.signal(signal.SIGHUP, before)


@pytest.mark.usefixtures("hangup")
def test_a_lost_terminal_is_a_stop_too(tmp_path: Path) -> None:
    """A dropped SSH session leaves no check running, although nobody can read the last line.

    Args:
        tmp_path: The tree.

    Returns:
        None

    Raises:
        AssertionError: If a process outlives the script or the status is wrong.
    """
    script = _tree(tmp_path)
    ours, theirs = pty.openpty()
    command = ["setsid", "--ctty", str(script), "held"]
    with subprocess.Popen(  # noqa: S603
        command, stdin=theirs, stdout=theirs, stderr=theirs, env=ENV
    ) as run:
        os.close(theirs)
        try:
            _wait_for(tmp_path / "started")
            os.close(ours)
            assert run.wait(timeout=20) == 129
        finally:
            run.kill()  # a stop that was not heard must fail the test, and not hold it for good
        assert (tmp_path / "cleaned").exists()


def test_ci_runs_every_shard_and_keeps_each_report() -> None:
    """The shard count is the length of the matrix, and no failed shard hides another.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If a shard could be left out or its report overwritten.
    """
    workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    job = workflow[workflow.index("\n  web-e2e:\n") : workflow.index("\n  secrets:\n")]
    assert "fail-fast: false" in job
    shards = re.search(r"^        shard: \[([\d, ]+)\]$", job, re.MULTILINE)
    assert shards is not None
    numbers = [int(n) for n in shards[1].split(",")]
    assert numbers == list(range(1, len(numbers) + 1))
    assert '"--shard=${{ matrix.shard }}/${{ strategy.job-total }}"' in job
    assert "name: playwright-report-${{ github.sha }}-${{ matrix.shard }}" in job


@pytest.mark.parametrize("newer", ["", "web/src/page.svelte", "web/package-lock.json"])
def test_the_browser_tests_refuse_an_old_build(tmp_path: Path, newer: str) -> None:
    """``make web-e2e-run`` builds nothing, so it runs only on a copy newer than its source.

    Args:
        tmp_path: A tree with the real Makefile and a test runner that says it ran.
        newer: The source file changed after the build; empty for none.

    Returns:
        None

    Raises:
        AssertionError: If old pages would be tested, or current ones would not.
    """
    shutil.copy(ROOT / "Makefile", tmp_path)
    for name in ("web/src/page.svelte", "web/static/icon", "web/scripts/build.js"):
        (tmp_path / name).parent.mkdir(parents=True)
        (tmp_path / name).touch()
    for name in ("web/vite.config.ts", "web/package-lock.json"):
        (tmp_path / name).touch()
    runner = tmp_path / "tests/e2e/container/run.sh"
    runner.parent.mkdir(parents=True)
    runner.write_text("#!/bin/sh\necho it ran\n", encoding="utf-8")
    runner.chmod(0o755)
    command = ["make", "--no-print-directory", "web-e2e-run", "VAKR_E2E_CONTAINER=1"]

    def run() -> tuple[int, bool, bool]:
        """Run the target.

        Args:
            None

        Returns:
            tuple[int, bool, bool]: Exit status, whether the tests ran, and
            whether the target asked for a build.

        Raises:
            subprocess.TimeoutExpired: If it does not end in 30 seconds.
        """
        done = subprocess.run(  # noqa: S603
            command, cwd=tmp_path, capture_output=True, text=True, timeout=30, check=False, env=ENV
        )
        return done.returncode, "it ran" in done.stdout, "run make web-e2e" in done.stderr

    assert run() == (2, False, True)  # no copy at all
    (tmp_path / "web/build-e2e").mkdir()
    later = time.time() + 60
    if newer:
        os.utime(tmp_path / newer, (later, later))
    assert run() == ((2, False, True) if newer else (0, True, False))


def test_the_browser_tests_serve_a_build_of_their_own() -> None:
    """The servers read the copy, so ``make check`` can build again beside them.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If the tests read ``web/build``, or git sees the copy.
    """
    servers = (ROOT / "web/e2e/servers.ts").read_text(encoding="utf-8")
    assert "'--web-dir', 'web/build-e2e'" in servers
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    assert "\ncp -R web/build web/build-e2e\n" in makefile.replace("\t", "")
    assert "web/build-e2e/" in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
