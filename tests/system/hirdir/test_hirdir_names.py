"""Tests of the names that the system test with hirdir gives its containers (CFG-025, E.91 #2).

They run the real ``lib.sh`` with a ``docker`` that only writes down what it was asked. Two
runs can go on one host, so a run may name nothing that another one made.

Dependencies:
    pytest: The test runner.
    bash: The harness's shell.

Example:
    $ uv run pytest tests/system/hirdir/test_hirdir_names.py
"""

import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
LIBRARIES = ("packaging/container/testlib.sh", "tests/system/mpos/lib.sh",
             "tests/system/hirdir/lib.sh")  # fmt: skip


def library(tmp_path: Path, script: str) -> tuple[int, str, list[str]]:
    """Run a few lines of bash after the three libraries, with a ``docker`` that writes.

    Args:
        tmp_path: Holds the stand-in and what it wrote.
        script: The lines.

    Returns:
        tuple[int, str, list[str]]: The status, the output, and each call of ``docker``.

    Raises:
        None
    """
    docker, calls = tmp_path / "docker", tmp_path / "calls"
    docker.write_text(f'#!/bin/bash\necho "$*" >>"{calls}"\n', encoding="utf-8")
    docker.chmod(0o755)
    calls.write_text("", encoding="utf-8")
    sourced = "; ".join(f". {name}" for name in LIBRARIES)
    done = subprocess.run(  # noqa: S603 - a fixed command
        ["/bin/bash", "-c", f"set -u; {sourced}; {script}"],
        cwd=REPO, env={"PATH": f"{tmp_path}:/usr/bin:/bin"}, check=False,
        capture_output=True, text=True, timeout=60)  # fmt: skip
    return done.returncode, done.stdout, calls.read_text(encoding="utf-8").splitlines()


def test_cfg025_a_run_removes_only_what_it_made(tmp_path: Path) -> None:
    """Each name has the run's number, and without one nothing is removed.

    Args:
        tmp_path: pytest's folder.

    Returns:
        None

    Raises:
        None
    """
    status, _, calls = library(tmp_path, "run=77; remove_all")
    assert status == 0
    assert calls == [
        *(f"rm --force vakr-hirdir-77-{part}" for part in ("east", "west", "sim", "hirdir")),
        *(f"network rm vakr-hirdir-77-{part}" for part in ("inter", "dev")),
    ]
    status, _, calls = library(tmp_path, "run=; remove_all")
    assert status != 0
    assert calls == []


def test_cfg025_a_command_reaches_the_container_of_its_own_run(tmp_path: Path) -> None:
    """``on`` of the two-position harness takes the names of this test.

    Args:
        tmp_path: pytest's folder.

    Returns:
        None

    Raises:
        None
    """
    _, _, calls = library(tmp_path, "run=77; on west true; on hirdir true; on nobody true")
    assert calls == ["exec vakr-hirdir-77-west true", "exec vakr-hirdir-77-hirdir true"]
