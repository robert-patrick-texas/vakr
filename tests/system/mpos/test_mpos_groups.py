"""Tests of the two-position harness's own shell code (MPOS-T01 to T12, Appendix E.91).

They run the real ``groups.sh`` and ``lib.sh``, with a ``docker`` that only writes down what
it was asked, and in place of ``run.sh`` a script that passes, fails, or waits. So they need
no Docker and no node, and say what the harness does with the result of a group: a group that
failed, or that ended without a word, may never read as a pass.

Dependencies:
    pytest: The test runner.
    bash, setsid: The harness's shell, and what gives each group its own process group.

Example:
    $ uv run pytest tests/system/mpos/test_mpos_groups.py
"""

import os
import shutil
import signal
import subprocess
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
MPOS = "tests/system/mpos"
NEEDED = (f"{MPOS}/groups.sh", f"{MPOS}/lib.sh", "packaging/container/jobs.sh",
          "packaging/container/testlib.sh", "packaging/container/Dockerfile.systemd")  # fmt: skip
DOCKER = """#!/bin/bash
echo "$*" >>"$FAKE_LOG"
if [ "$1 $2" = "network create" ] && [[ " ${FAKE_TAKEN:-} " == *" $4 "* ]]; then
    echo "invalid pool request: Pool overlaps with other one on this address space" >&2
    exit 1
fi
"""
GROUP = """#!/bin/bash
# In place of run.sh: FAKE_<group> says how the group ends; it passes by default.
how=FAKE_${1//-/_}
echo "PASS  a check of $1"
echo "TIME    12 s  MPOS-T01: a partition"
case ${!how:-pass} in
    pass) echo "mpos-test $1: all checks passed" ;;
    fail) echo "FAIL  another check of $1"; exit 1 ;;
    silent) exit 0 ;;
    wait)
        trap 'echo "stopped $1" >>"$FAKE_LOG"; exit 143' TERM
        echo "started $1" >>"$FAKE_LOG"
        sleep 60 ;;
esac
"""


@pytest.fixture
def harness(tmp_path: Path) -> Path:
    """Make a folder with the real harness, a ``docker`` that writes, and packages to name.

    Args:
        tmp_path: pytest's folder.

    Returns:
        Path: The folder, laid out as the repository is.

    Raises:
        None
    """
    for name in NEEDED:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / name, tmp_path / name)
    for name, text in ((f"{MPOS}/run.sh", GROUP), ("bin/docker", DOCKER)):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
        (tmp_path / name).chmod(0o755)
    for name in ("new.deb", "old.deb", "log"):
        (tmp_path / name).touch()
    return tmp_path


def environment(harness: Path, **settings: str) -> dict[str, str]:
    """Return the environment of one run, with none of the caller's MPOS settings.

    Args:
        harness: The folder of ``harness``.
        **settings: What the run sets.

    Returns:
        dict[str, str]: The environment.

    Raises:
        None
    """
    kept = {k: v for k, v in os.environ.items() if not k.startswith("MPOS_")}
    own = {"PATH": f"{harness}/bin:{kept['PATH']}", "FAKE_LOG": f"{harness}/log"}
    return kept | own | {"DEB": "new.deb"} | settings


def run_groups(harness: Path, **settings: str) -> tuple[int, list[str], str]:
    """Run ``groups.sh`` to its end.

    Args:
        harness: The folder of ``harness``.
        **settings: The run's settings.

    Returns:
        tuple[int, list[str], str]: The exit status, the groups that started, and the output.

    Raises:
        None
    """
    done = subprocess.run(  # noqa: S603 - this checkout's script
        [harness / MPOS / "groups.sh"], env=environment(harness, **settings), check=False,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60)  # fmt: skip
    started = [line.split()[3] for line in done.stdout.splitlines() if ": start: group " in line]
    return done.returncode, started, done.stdout


def library(harness: Path, script: str, **settings: str) -> subprocess.CompletedProcess[str]:
    """Run a few lines of bash with the harness's ``lib.sh``, after the shared ``testlib.sh``.

    Args:
        harness: The folder of ``harness``.
        script: The lines.
        **settings: Environment for them.

    Returns:
        subprocess.CompletedProcess[str]: What they printed, and their status.

    Raises:
        None
    """
    return subprocess.run(  # noqa: S603 - a fixed command
        ["/bin/bash", "-c", f"set -u; . packaging/container/testlib.sh; . {MPOS}/lib.sh; {script}"],
        cwd=harness,
        env=environment(harness, **settings),
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )


@pytest.mark.parametrize(
    ("settings", "groups"),
    [
        ({}, ["cut", "side", "retire", "add"]),
        ({"MPOS_GROUPS": "cut,add"}, ["cut", "add"]),
        ({"MPOS_FEATURES": "none"}, ["cut"]),
        ({"MPOS_OLD_DEB": "old.deb"}, ["update-primary"]),
        ({"MPOS_OLD_DEB": "old.deb", "MPOS_UPDATE_FIRST": "peer"}, ["update-peer"]),
        (
            {"MPOS_OLD_DEB": "old.deb", "MPOS_UPDATE_FIRST": "both"},
            ["update-primary", "update-peer"],
        ),
        ({"MPOS_OLD_DEB": "old.deb", "MPOS_GROUPS": "side,update"}, ["side", "update-primary"]),
    ],
)
def test_e91_runs_the_groups_that_were_asked_for(
    harness: Path, settings: dict[str, str], groups: list[str]
) -> None:
    """E.91 #1: each setting starts its groups, and a run where each passed exits 0.

    Args:
        harness: The harness with a ``docker`` that writes.
        settings: The run's settings.
        groups: The groups that must start.

    Returns:
        None

    Raises:
        None
    """
    status, started, output = run_groups(harness, **settings)
    assert (status, started) == (0, groups), output
    assert output.endswith("mpos-test: all checks passed\n")


@pytest.mark.parametrize(
    "settings",
    [
        {"MPOS_GROUPS": "cut,sides"},
        {"MPOS_GROUPS": "update"},
        {"MPOS_GROUPS": "side", "MPOS_FEATURES": "roles"},
        {"MPOS_OLD_DEB": "old.deb", "MPOS_FEATURES": "none"},
        {"MPOS_OLD_DEB": "old.deb", "MPOS_UPDATE_FIRST": "west"},
        {"MPOS_SIZE": "large"},
        {"DEB": "missing.deb"},
    ],
)
def test_e91_a_run_that_can_not_test_what_was_asked_is_no_pass(
    harness: Path, settings: dict[str, str]
) -> None:
    """E.91 #1: a setting that the harness can't follow stops it with status 2, before any group.

    Args:
        harness: The harness with a ``docker`` that writes.
        settings: The run's settings, one of them wrong.

    Returns:
        None

    Raises:
        None
    """
    status, started, output = run_groups(harness, **settings)
    assert (status, started) == (2, []), output


@pytest.mark.parametrize("how", ["fail", "silent"])
def test_e91_one_group_that_did_not_pass_fails_the_run(harness: Path, how: str) -> None:
    """E.91 #1: a failed check fails the run, and so does a group that ends without its summary.

    Args:
        harness: The harness with a ``docker`` that writes.
        how: How the group ``retire`` ends.

    Returns:
        None

    Raises:
        None
    """
    status, started, output = run_groups(harness, FAKE_retire=how)
    assert (status, len(started)) == (1, 4), output
    assert "retire: FAILED in 12 s" in output
    assert "cut: passed in 12 s" in output
    assert output.endswith("mpos-test: FAILED\n")


@pytest.mark.parametrize(("sent", "status"), [(signal.SIGTERM, 143), (signal.SIGINT, 130)])
def test_e91_a_stop_ends_each_group_and_cleans_up(
    harness: Path, sent: signal.Signals, status: int
) -> None:
    """E.91 #2: TERM and INT reach each group at once, and the run's image and work go.

    Args:
        harness: The harness with a ``docker`` that writes.
        sent: The signal.
        status: The exit status that says so.

    Returns:
        None

    Raises:
        None
    """
    log = harness / "log"
    settings = environment(harness, MPOS_GROUPS="cut,add", FAKE_cut="wait", FAKE_add="wait")
    # Tests that a shell started in the background ignore INT, and a script that starts so can't
    # trap it. A handler here gives the script the default again.
    kept = signal.signal(signal.SIGINT, signal.default_int_handler)
    run = subprocess.Popen(  # noqa: S603 - this checkout's script
        [harness / MPOS / "groups.sh"], env=settings, stdout=subprocess.DEVNULL
    )
    signal.signal(signal.SIGINT, kept)
    with run:
        deadline = time.monotonic() + 30
        while log.read_text(encoding="utf-8").count("started") < 2:
            assert time.monotonic() < deadline, "the groups did not start"
            time.sleep(0.05)
        run.send_signal(sent)
        assert run.wait(timeout=30) == status
    said = log.read_text(encoding="utf-8").splitlines()
    assert {"stopped cut", "stopped add"} <= set(said)
    assert said[-1] == f"image rm vakr-systemd-test:run-{run.pid}"
    assert not (harness / "dist/mpos-test" / str(run.pid) / "work").exists()


def test_e91_a_stop_of_make_reaches_the_groups(harness: Path) -> None:
    """E.91 #2: TERM to ``make mpos-test`` alone stops the groups too, and make waits for them.

    Args:
        harness: The harness with a ``docker`` that writes.

    Returns:
        None

    Raises:
        None
    """
    log = harness / "log"
    settings = environment(harness, MPOS_GROUPS="cut", FAKE_cut="wait")
    with subprocess.Popen(  # noqa: S603 - this checkout's Makefile
        ["make", "-f", REPO / "Makefile", "mpos-test"],  # noqa: S607
        cwd=harness, env=settings, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    ) as make:  # fmt: skip
        deadline = time.monotonic() + 30
        while "started cut" not in log.read_text(encoding="utf-8"):
            assert time.monotonic() < deadline, "the group did not start"
            time.sleep(0.05)
        make.send_signal(signal.SIGTERM)
        assert make.wait(timeout=30) != 0
    said = log.read_text(encoding="utf-8").splitlines()
    assert "stopped cut" in said
    assert said[-1].startswith("image rm vakr-systemd-test:run-")
    assert not list(harness.glob("dist/mpos-test/*/work"))


def test_e91_a_network_is_made_and_never_looked_for_first(harness: Path) -> None:
    """E.91 #2: the first /24 that Docker gives is taken; with none left the reason is shown.

    Args:
        harness: The harness with a ``docker`` that refuses the networks in ``FAKE_TAKEN``.

    Returns:
        None

    Raises:
        None
    """
    taken = [f"172.29.{third}.0/24" for third in range(100, 164)]
    made = library(harness, "free_network one 172.29 100 163", FAKE_TAKEN=" ".join(taken[:2]))
    assert (made.returncode, made.stdout) == (0, "172.29.102.\n")
    none = library(harness, "free_network two 172.29 100 163", FAKE_TAKEN=" ".join(taken))
    assert (none.returncode, none.stdout) == (1, "")
    assert "Pool overlaps" in none.stderr


def test_e91_a_group_removes_only_what_it_made(harness: Path) -> None:
    """E.91 #2: each name has the run and the group, and without them nothing is removed.

    Args:
        harness: The harness with a ``docker`` that writes.

    Returns:
        None

    Raises:
        None
    """
    assert library(harness, "group=add; remove_all", MPOS_RUN="77").returncode == 0
    removed = (harness / "log").read_text(encoding="utf-8").splitlines()
    assert removed == [
        *(f"rm --force vakr-mpos-77-add-{part}" for part in ("east", "west", "sim")),
        *(f"network rm vakr-mpos-77-add-{part}" for part in ("inter", "dev")),
    ]
    assert library(harness, "group=; remove_all", MPOS_RUN="77").returncode != 0
    assert (harness / "log").read_text(encoding="utf-8").splitlines() == removed


@pytest.mark.parametrize(("status", "times"), [(0, 1), (1, 1), (143, 6)])
def test_e91_after_a_stop_a_group_looks_again_for_what_docker_still_made(
    harness: Path, status: int, times: int
) -> None:
    """E.91 #2: Docker finishes a container whose ``docker run`` was cut off: a stop waits for it.

    Args:
        harness: The harness with a ``docker`` that writes.
        status: How the group ended; 143 is a stop.
        times: How often it removes what has its name.

    Returns:
        None

    Raises:
        None
    """
    script = f"sleep() {{ :; }}; group=add; remove_for_good {status}"
    library(harness, script, MPOS_RUN="77")
    said = (harness / "log").read_text(encoding="utf-8").splitlines()
    assert said.count("rm --force vakr-mpos-77-add-east") == times


def test_e91_waits_look_each_2_s_and_holds_keep_their_time(harness: Path) -> None:
    """E.91 #3: an event is looked for each 2 s; a hold sleeps its whole time.

    Args:
        harness: The harness's folder.

    Returns:
        None

    Raises:
        None
    """
    script = """
        slept=""; sleep() { slept+=" $1"; }
        looks=0; third() { looks=$((looks + 1)); [ "$looks" = 3 ]; }
        wait_until 60 third; echo "wait$slept"
        slept=""; hold 130 nothing >/dev/null; echo "hold$slept"
    """
    assert library(harness, script).stdout == "wait 2 2\nhold 60 60 10\n"


def test_e91_each_section_says_how_long_it_took(harness: Path) -> None:
    """E.91 #5: the next section, and so the summary too, prints the time of the one before.

    Args:
        harness: The harness's folder.

    Returns:
        None

    Raises:
        None
    """
    script = 'section "MPOS-T01: a cut"; SECONDS=$((SECONDS + 75)); section summary'
    said = library(harness, script).stdout.replace(" 76 s", " 75 s")  # a second may turn between
    assert said == "\n== MPOS-T01: a cut\nTIME    75 s  MPOS-T01: a cut\n\n== summary\n"
