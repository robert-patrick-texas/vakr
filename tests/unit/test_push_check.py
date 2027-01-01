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
    Writes only beneath ``tmp_path``. The targets are ``sleep``, ``echo`` and
    ``touch``.

Example:
    $ uv run pytest tests/unit/test_push_check.py
"""

import os
import re
import shutil
import signal
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# `make check` runs these tests too: its own flags must not reach the test's make.
ENV = {k: v for k, v in os.environ.items() if k not in {"MAKE", "MAKEFLAGS", "MAKELEVEL", "MFLAGS"}}
MAKEFILE = """
good:
\t@echo fine
bad:
\t@echo the reason; exit 3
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
        deadline = time.monotonic() + 20
        while not (tmp_path / "started").exists():
            assert time.monotonic() < deadline, "the target did not start"
            time.sleep(0.02)
        run.send_signal(signal.SIGTERM)
        assert run.wait(timeout=20) == 143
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
