# ruff: noqa: S101 - pytest assertions (the repo's tests/** ignore does not reach here)
"""Jobs of the test scripts that run side by side: ``packaging/container/jobs.sh`` (E.92).

``make package-test``, ``make resilience-test`` and ``make mpos-test`` start their parts with these
functions. A part that failed must fail the run, each log must be printed, and a run that is
stopped must stop its parts at once, also one that is in the middle of a long ``sleep``: only then
can it remove its containers in time.

Dependencies:
    pytest; bash and setsid.

Example:
    $ uv run pytest packaging/tests/test_jobs.py
"""

import re
import signal
import subprocess
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
JOBS = REPO / "packaging/container/jobs.sh"


def script(tmp_path: Path, body: str) -> list[str]:
    """Return the command that runs ``body`` after ``jobs.sh``, with its logs in ``tmp_path``.

    Args:
        tmp_path: The folder of the logs.
        body: The shell code.

    Returns:
        list[str]: The command.

    Raises:
        None
    """
    return ["/bin/bash", "-c", f'JOBS_BY=demo JOBS_LOGS="{tmp_path}"; . "{JOBS}"; {body}']


def test_a_failed_job_fails_the_run_and_every_log_is_printed(tmp_path: Path) -> None:
    """The status of the failed job comes back, beside one that passed after it.

    Args:
        tmp_path: The folder of the logs.

    Returns:
        None

    Raises:
        None
    """
    body = """start_job bad "the bad one" bash -c 'echo from bad; exit 7'
        start_job good "the good one" bash -c 'sleep 0.3; echo from good'
        await_jobs bad good; echo "status $?, ${job_end[bad]%,*}, ${job_end[good]%,*}" """
    ran = subprocess.run(  # noqa: S603 - fixed commands
        script(tmp_path, body), capture_output=True, text=True, check=True
    )
    assert "from bad" in ran.stdout
    assert "from good" in ran.stdout
    assert "demo: FAIL: the bad one (exit 7, " in ran.stdout
    assert ran.stdout.endswith("status 7, exit 7, exit 0\n")


def test_a_stopped_run_stops_a_job_in_its_sleep_and_lets_it_clean_up(tmp_path: Path) -> None:
    """TERM ends a job that leads its own group at once, and the job's own trap runs.

    Without the group's signal, bash in the job would first wait for the end of its ``sleep``.

    Args:
        tmp_path: The folder of the logs.

    Returns:
        None

    Raises:
        None
    """
    (tmp_path / "part.sh").write_text(
        f"trap 'echo removed >\"{tmp_path}/cleaned\"' EXIT\ntrap 'exit 143' TERM\n"
        f'touch "{tmp_path}/ready"\nsleep 60\n',
        encoding="utf-8",
    )
    body = f"""trap stop_jobs EXIT; trap 'exit 143' TERM
        start_job part "a part" setsid bash "{tmp_path}/part.sh"; await_jobs part"""
    with subprocess.Popen(script(tmp_path, body), stdout=subprocess.DEVNULL) as run:  # noqa: S603
        deadline = time.monotonic() + 30
        while not (tmp_path / "ready").exists():
            assert time.monotonic() < deadline, "the job did not start"
            time.sleep(0.05)
        run.send_signal(signal.SIGTERM)
        assert run.wait(timeout=30) == 143
    assert (tmp_path / "cleaned").read_text(encoding="utf-8") == "removed\n"


def test_a_stop_waits_although_a_second_signal_ended_the_first_wait(tmp_path: Path) -> None:
    """``make`` hands on a TERM that the script had already, and bash then ends one ``wait``.

    Args:
        tmp_path: The folder of the logs.

    Returns:
        None

    Raises:
        None
    """
    body = """wait() { [ -n "${waited-}" ] || { waited=1; return 143; }; builtin wait "$@"; }
        start_job part "a part" setsid bash -c 'trap "sleep 0.5; echo removed; exit 143" TERM
            echo up; while :; do sleep 0.05; done'
        until grep -q up "$JOBS_LOGS/part.log"; do sleep 0.05; done
        stop_jobs; cat "$JOBS_LOGS/part.log" """
    ran = subprocess.run(  # noqa: S603 - fixed commands
        script(tmp_path, body), capture_output=True, text=True, check=True, timeout=30
    )
    assert ran.stdout.endswith("removed\n")


def test_each_script_ignores_a_second_signal_before_it_cleans_up() -> None:
    """A second TERM between the trap and the clean-up ended the clean-up: containers stayed.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    scripts = [*(REPO / "packaging").glob("*.sh"), *(REPO / "tests/system").glob("*/*.sh")]
    traps = {
        path.relative_to(REPO).as_posix(): re.findall(
            r"^trap '(.*)' (INT|TERM)$", path.read_text(encoding="utf-8"), re.MULTILINE
        )
        for path in scripts
        if "\ntrap cleanup EXIT\n" in path.read_text(encoding="utf-8")
    }
    assert len(traps) == 8
    for name, found in traps.items():
        assert [signal_name for _, signal_name in found] == ["INT", "TERM"], name
        assert all(action.startswith('trap "" INT TERM; ') for action, _ in found), name
