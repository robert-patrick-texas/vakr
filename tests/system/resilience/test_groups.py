"""Tests of the groups of the resilience harness: scenarios, networks and names (E.92).

``make resilience-test`` runs two groups side by side. These tests run the shell functions of
``lib.sh`` and ``run.sh`` with a stand-in for ``docker``: every scenario belongs to one group, a
name with a mistake stops the run, a taken network leads to the next one, and a group removes its
own containers and network alone. They also run a copy of ``run.sh`` with a stand-in for
``group.sh``: each group gets its own scenarios, and a run passes only when every group passed.

Dependencies:
    pytest: The test runner.
    bash: The harness's shell.

Example:
    $ uv run pytest tests/system/resilience/test_groups.py
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).parent
ROOT = HERE.parents[2]
TESTLIB = ROOT / "packaging/container/testlib.sh"
EVERY = "update,restart,reboot,storage,power"


def shell(tmp_path: Path, script: str, docker: str = "exit 1") -> subprocess.CompletedProcess[str]:
    """Run ``script`` after the libraries, as run 7's group ``stops``, with a stand-in ``docker``.

    Args:
        tmp_path: Holds the stand-in, and ``calls``, the arguments of each call.
        script: The shell code.
        docker: What the stand-in does after it noted the call.

    Returns:
        subprocess.CompletedProcess[str]: Its status and output.

    Raises:
        None
    """
    fake = tmp_path / "docker"
    fake.write_text(f'#!/bin/bash\necho "$*" >>"{tmp_path}/calls"\n{docker}\n', encoding="utf-8")
    fake.chmod(0o755)
    return subprocess.run(  # noqa: S603 - fixed commands on this checkout's script
        ["/bin/bash", "-c", f'RUN=7 GROUP=stops; . "{TESTLIB}"; . "{HERE}/lib.sh"; {script}'],
        env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"},
        capture_output=True, text=True, check=False,
    )  # fmt: skip


def whole_run(
    tmp_path: Path, group: str, scenarios: str = EVERY
) -> subprocess.CompletedProcess[str]:
    """Run a copy of ``run.sh`` in ``tmp_path``, with stand-ins for ``group.sh`` and ``docker``.

    The run folder exists before the run, with an old ``faults/events.tsv`` in it: the shell that
    writes it becomes ``run.sh`` and keeps its process ID, which names the folder.

    Args:
        tmp_path: The folder of the copy.
        group: What the stand-in for ``group.sh`` does after it printed its group and scenarios.
        scenarios: ``RESIL_SCENARIOS``.

    Returns:
        subprocess.CompletedProcess[str]: Its status and output, the log of each group included.

    Raises:
        None
    """
    for name in (
        "tests/system/resilience/run.sh",
        "tests/system/resilience/lib.sh",
        "packaging/container/jobs.sh",
        "packaging/container/Dockerfile.systemd",
    ):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, tmp_path / name)
    for name, body in (
        ("tests/system/resilience/group.sh", f'echo "ran $2: $3"\n{group}'),
        ("docker", "exit 0"),
    ):
        (tmp_path / name).write_text(f"#!/bin/bash\n{body}\n", encoding="utf-8")
        (tmp_path / name).chmod(0o755)
    (tmp_path / "vakr.deb").touch()
    old = "dist/resilience-test/run-$$/faults"
    start = f"mkdir -p {old}; echo old >{old}/events.tsv; exec tests/system/resilience/run.sh"
    return subprocess.run(  # noqa: S603 - fixed commands on a copy of this checkout's script
        ["/bin/bash", "-c", start], cwd=tmp_path,
        env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "DEB": "vakr.deb",
             "RESIL_SCENARIOS": scenarios},
        capture_output=True, text=True, check=False,
    )  # fmt: skip


@pytest.mark.parametrize(
    ("chosen", "stops", "faults"),
    [
        (EVERY, "update,restart,reboot", "storage,power"),
        ("power,restart", "restart", "power"),
        ("storage", "", "storage"),
    ],
)
def test_each_chosen_scenario_runs_in_one_group(
    tmp_path: Path, chosen: str, stops: str, faults: str
) -> None:
    """``RESIL_SCENARIOS`` chooses as before; a group with none of its scenarios does not run.

    Args:
        tmp_path: See ``shell``.
        chosen: The comma list.
        stops: What the group ``stops`` runs.
        faults: What the group ``faults`` runs.

    Returns:
        None

    Raises:
        None
    """
    ran = shell(tmp_path, f'scenarios_of stops "{chosen}"; scenarios_of faults "{chosen}"')
    assert ran.stdout.split("\n") == [stops, faults, ""]


def test_a_scenario_with_a_mistake_in_its_name_stops_the_run() -> None:
    """``run.sh`` exits 2 before it builds or starts anything, and never passes on no scenario.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    for names in ("storge", "power,storge", ",", " ", "storage power"):
        ran = subprocess.run(  # noqa: S603 - this checkout's script
            [HERE / "run.sh"], env={**os.environ, "RESIL_SCENARIOS": names, "DEB": "/none.deb"},
            capture_output=True, text=True, check=False,
        )  # fmt: skip
        assert ran.returncode == 2, names
        assert "no scenario" in ran.stdout, names


def test_a_taken_network_leads_to_the_next(tmp_path: Path) -> None:
    """Docker refuses a taken subnet, and the group takes the next; it never looks first.

    Args:
        tmp_path: See ``shell``.

    Returns:
        None

    Raises:
        None
    """
    taken = '[[ "$*" == *172.29.8[67].* ]] && { echo "Pool overlaps"; exit 1; }; exit 0'
    ran = shell(tmp_path, 'make_network && echo "$NET_PREFIX $NODE_IP $SIM_IP"', taken)
    assert ran.stdout == "172.29.88. 172.29.88.20 172.29.88.2\n"
    calls = (tmp_path / "calls").read_text(encoding="utf-8").splitlines()
    assert calls == [
        f"network create --subnet 172.29.{third}.0/24 vakr-acc06-7-stops-net"
        for third in (86, 87, 88)
    ]


def test_no_free_network_is_told_with_dockers_reason(tmp_path: Path) -> None:
    """After ten refusals the group fails and prints what Docker said.

    Args:
        tmp_path: See ``shell``.

    Returns:
        None

    Raises:
        None
    """
    ran = shell(tmp_path, "make_network", 'echo "Pool overlaps"; exit 1')
    assert ran.returncode == 1
    assert "Pool overlaps" in ran.stderr
    assert len((tmp_path / "calls").read_text(encoding="utf-8").splitlines()) == 10


def test_a_group_removes_its_own_containers_and_network_alone(tmp_path: Path) -> None:
    """Every name that ``remove_all`` gives Docker is of this run and this group.

    Args:
        tmp_path: See ``shell``.

    Returns:
        None

    Raises:
        None
    """
    gone = '[ "$1 $2" = "network inspect" ] && exit 1; exit 0'
    assert shell(tmp_path, "remove_all", gone).returncode == 0
    calls = (tmp_path / "calls").read_text(encoding="utf-8").splitlines()
    assert calls == [
        "rm --force vakr-acc06-7-stops-node vakr-acc06-7-stops-sim",
        "network rm vakr-acc06-7-stops-net",
        "network inspect vakr-acc06-7-stops-net",
    ]


@pytest.mark.parametrize(
    ("group", "status", "end"),
    [
        ("exit 0", 0, "resilience-test: all checks passed\n"),
        ('[ "$2" != stops ] || exit 3', 1, "resilience-test: FAILED; "),
        ('[ "$2" != faults ] || exit 3', 1, "resilience-test: FAILED; "),
    ],
)
def test_a_run_passes_only_when_every_group_passed(
    tmp_path: Path, group: str, status: int, end: str
) -> None:
    """One failed group fails the run, whichever it is, and each group gets its own scenarios.

    Args:
        tmp_path: See ``whole_run``.
        group: See ``whole_run``.
        status: The exit status of the run.
        end: What its last line begins with.

    Returns:
        None

    Raises:
        None
    """
    ran = whole_run(tmp_path, group)
    assert ran.returncode == status
    assert ran.stdout.splitlines(keepends=True)[-1].startswith(end)
    assert sorted(line for line in ran.stdout.splitlines() if line.startswith("ran ")) == [
        "ran faults: storage,power",
        "ran stops: update,restart,reboot",
    ]


def test_a_space_after_a_comma_drops_no_scenario(tmp_path: Path) -> None:
    """Both scenarios of ``update, storage`` run: a dropped one would pass without its test.

    Args:
        tmp_path: See ``whole_run``.

    Returns:
        None

    Raises:
        None
    """
    ran = whole_run(tmp_path, "exit 0", " update, storage")
    assert ran.returncode == 0
    assert "\nran stops: update\n" in ran.stdout
    assert "\nran faults: storage\n" in ran.stdout


def test_a_run_starts_with_an_empty_folder(tmp_path: Path) -> None:
    """Process IDs come round again: an old run log would read as silent loss in the accounting.

    Args:
        tmp_path: See ``whole_run``.

    Returns:
        None

    Raises:
        None
    """
    whole_run(tmp_path, "exit 0")
    (folder,) = (tmp_path / "dist/resilience-test").iterdir()
    assert sorted(path.name for path in folder.iterdir()) == ["faults.log", "stops.log"]
