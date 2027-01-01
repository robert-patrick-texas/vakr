"""The long tests update a node from the newest release, and never from an older one (E.93).

``tests/system/build-candidate.sh`` names the package under test. Until the release commit
``VERSION`` holds the last release, and a package of that version would be updated from the
release before it: the update that users make would run in no long test. The script runs
here as it is, in a small repository of its own. Only the list of published releases and
the build stand in, so nothing goes over the network and nothing is built.

Dependencies:
    bash, git: Run the script.
    tests/system/resilience/update.sh: The release that the tests start from.

Example:
    $ uv run pytest tests/unit/test_build_candidate.py
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
RELEASED = "1.3.0"
GIT = f"""#!/bin/sh
[ "$1" = ls-remote ] || exec {shutil.which("git")} "$@"
cat published
"""
UV = f"""#!/bin/sh
shift 2
[ "$1" = python ] && shift
exec {sys.executable} "$@"
"""
BUILD = """#!/bin/sh
echo "$1 ${VERSION_OVERRIDE:-$(cat VERSION)}" >built
"""


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """Make a repository whose release 1.3.0 is published, with the real scripts.

    Args:
        tmp_path: pytest's folder.

    Returns:
        Path: The repository; ``HEAD`` is the release's commit.

    Raises:
        subprocess.CalledProcessError: If git fails.
    """
    root = tmp_path / "repo"
    (root / "tests/system").mkdir(parents=True)
    shutil.copy(ROOT / "tests/system/build-candidate.sh", root / "tests/system")
    (root / "tests/system/resilience").symlink_to(ROOT / "tests/system/resilience")
    (root / "tools").symlink_to(ROOT / "tools")
    for name, text in (("bin/git", GIT), ("bin/uv", UV), ("packaging/build-deb.sh", BUILD)):
        path = root / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)
    (root / "VERSION").write_text(f"{RELEASED}\n", encoding="utf-8")
    tags = [f"0\trefs/tags/v{version}\n" for version in ("1.2.0", RELEASED, "1.1.0")]
    (root / "published").write_text("".join(tags), encoding="utf-8")
    git(root, "init", "--quiet")
    commit(root)
    git(root, "tag", "--annotate", f"v{RELEASED}", "--message", "x")
    return root


def git(root: Path, *args: str) -> None:
    """Run git as a person with no configuration of their own.

    Args:
        root: The repository.
        *args: git's arguments.

    Returns:
        None

    Raises:
        subprocess.CalledProcessError: If git fails.
    """
    who = ("user.name=x", "user.email=x@example.com", "commit.gpgsign=0", "tag.gpgsign=0")
    options = [part for setting in who for part in ("-c", setting)]
    subprocess.run(["git", "-C", str(root), *options, *args], check=True)  # noqa: S603, S607


def commit(root: Path) -> None:
    """Commit, with or without a change.

    Args:
        root: The repository.

    Returns:
        None

    Raises:
        subprocess.CalledProcessError: If git fails.
    """
    git(root, "commit", "--quiet", "--allow-empty", "--message", "x")


def built(root: Path) -> str:
    """Run the script, and say what it built.

    Args:
        root: The repository.

    Returns:
        str: The folder and the version, or ``""`` when nothing was built.

    Raises:
        None
    """
    env = {**os.environ, "PATH": f"{root / 'bin'}:{os.environ['PATH']}"}
    env.pop("VERSION_OVERRIDE", None)
    script = root / "tests/system/build-candidate.sh"
    done = subprocess.run([script, "out"], env=env, check=False, capture_output=True)  # noqa: S603
    left = root / "built"
    assert (done.returncode == 0) == left.exists(), done.stderr.decode()
    return left.read_text(encoding="utf-8").strip() if left.exists() else ""


def test_qg016_after_a_release_the_package_is_the_next_version(repo: Path) -> None:
    """So ``previous_release`` gives 1.3.0, which users run, and not 1.2.0.

    Args:
        repo: The repository.

    Returns:
        None

    Raises:
        None
    """
    commit(repo)
    assert built(repo) == "out 1.3.1"


def test_qg016_the_commit_of_a_release_keeps_its_version(repo: Path) -> None:
    """Before the tag nobody published it, and on the tag it is the release itself.

    Args:
        repo: The repository.

    Returns:
        None

    Raises:
        None
    """
    assert built(repo) == "out 1.3.0"
    (repo / "VERSION").write_text("1.4.0\n", encoding="utf-8")
    commit(repo)
    assert built(repo) == "out 1.4.0"


def test_qg016_without_the_list_of_releases_nothing_is_built(repo: Path) -> None:
    """A guess could start the update from the wrong release without a word.

    Args:
        repo: The repository.

    Returns:
        None

    Raises:
        None
    """
    commit(repo)
    (repo / "published").unlink()
    assert built(repo) == ""
