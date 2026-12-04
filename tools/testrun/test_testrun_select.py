# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Tests for testrun's changed-area selection (QG-014, Appendix E.40).

Each test builds a small git repository under ``tmp_path``: a source package,
tests, two tools, packaging, a system test script, and documents. It commits
that on ``main``, changes files on a branch or in the working tree, and checks
that each change either selects every test that can depend on it or runs
every test. The six ``*_regression`` tests copy the six real changes that the
first, import-graph rule missed on 2026-12-04.

Dependencies:
    pytest: Test runner; ``tmp_path`` holds the repository.
    subprocess: Runs git to build the repository.
    testrun_select: Module under test, on the pytest path.

Safety:
    Tests only write beneath ``tmp_path``.

Example:
    $ uv run pytest tools/testrun/test_testrun_select.py
"""

import subprocess
from pathlib import Path

import pytest
from testrun import changed_files
from testrun_select import Rules, select

RULES = Rules(
    base="main",
    trees=("src", "tests", "tools", "packaging/tests"),
    tools=("tools/*",),
    documents=("docs/**", "web/**", ".github/**", "*.md"),
    always=("tests/unit/test_demo_arch.py",),
)
FILES = {
    "pyproject.toml": "[project]\nname = 'demo'\n",
    "README.md": "# demo\n",
    "src/pkg/__init__.py": "",
    "src/pkg/core.py": "VALUE = 1\nNOTE = 'latest_test_demo_alone'  # not a name of it\n",
    "src/pkg/cli.py": "COMMANDS = {'config': 'pkg.cmd_config'}  # loaded with importlib\n",
    "src/pkg/cmd_config.py": "NAME = 'show'\n",
    "src/pkg/field.py": "PYZ = 'vakr-kit.pyz'\n",
    "src/pkg/defaults/options.toml": "a = 1\n",
    "tests/__init__.py": "",
    "tests/unit/__init__.py": "",
    "tests/unit/demo_helper.py": "def make():\n    return 1\n",
    "tests/unit/test_demo_arch.py": "SOURCES = 'src'\n",
    "tests/unit/test_demo_core.py": "from pkg.core import VALUE\n",
    "tests/unit/test_demo_alone.py": "import json\n",
    "tests/unit/test_demo_base.py": "def seed():\n    return 1\n",
    "tests/unit/test_demo_user.py": "from tests.unit.test_demo_base import seed\n",
    "tests/unit/test_demo_render.py": "from pkg.cli import COMMANDS\n",
    "tests/unit/test_demo_docs.py": "GUIDE = 'docs/demo-guide.md'\n",
    "tests/unit/test_demo_field_cmd.py": "CONFIG = 'tools/demofield/demofield.toml'\n",
    "tests/unit/test_demo_currency.py": "CONFIG = 'tools/demo-updates/demo-updates.toml'\n",
    "tests/unit/test_demo_reports.py": "from demoacc_render import NAMES\n",
    "tests/system/demo/run.sh": 'docker run "${ICMP_RANGE_OPT[@]}" node\n',
    "packaging/systemd/demo-update.service": "[Service]\n",
    "packaging/tests/test_demo_spec.py": "UNIT = 'demo-update.service'\n",
    "tools/demofield/demofield.toml": "[app]\ncommands = []\n",
    "tools/demofield/demofield_run.py": "CONFIG = 'demofield.toml'\n",
    "tools/demofield/test_demofield_run.py": "import demofield_run\n",
    "tools/demo-updates/demo-updates.toml": "[lockfile]\n",
    "tools/demo-updates/demoupd_config.py": "FILE = 'demo-updates.toml'\n",
    "tools/demo-updates/test_demoupd_config.py": "import demoupd_config\n",
    "tools/demoacc/demoacc_format.py": "WIDTH = 8\n",
    "tools/demoacc/demoacc_render.py": "from demoacc_format import WIDTH\nNAMES = WIDTH\n",
    "tools/demoacc/test_demoacc_render.py": "import demoacc_render\n",
    "tools/demorel/demorel_notes.py": "LOG = 'DEMOLOG.md'\n",
    "tools/demorel/test_demorel_notes.py": "import demorel_notes\n",
    "DEMOLOG.md": "# Changelog\n",
    "docs/demo-guide.md": "# Guide\n",
    "docs/demo-notes.md": "# Notes\n",
    "docs/api/demo-api.json": "{}\n",
    "src/pkg/api.py": "FILE = 'demo-api.json'\n",
}
ALWAYS = "tests/unit/test_demo_arch.py"


def _git(repo: Path, *args: str) -> None:
    """Run one git command in the test repository.

    Args:
        repo: The repository.
        *args: git arguments.

    Returns:
        None

    Raises:
        subprocess.CalledProcessError: If git fails.
    """
    subprocess.run(  # noqa: S603 - fixed git arguments in a test repository
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],  # noqa: S607
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """Build and commit the demo repository on ``main``, then branch off.

    Args:
        tmp_path: The test directory.

    Returns:
        Path: The repository root, on branch ``work``.

    Raises:
        None
    """
    for name, text in FILES.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "start")
    _git(tmp_path, "switch", "-q", "-c", "work")
    return tmp_path


def _edit(repo: Path, name: str, text: str = "# changed\n") -> None:
    """Append text to one file of the repository.

    Args:
        repo: The repository.
        name: The file, relative to ``repo``.
        text: What to append.

    Returns:
        None

    Raises:
        None
    """
    with (repo / name).open("a", encoding="utf-8") as handle:
        handle.write(text)


def _run(repo: Path) -> tuple[list[str], bool, str]:
    """Select tests for the repository's current changes.

    Args:
        repo: The repository.

    Returns:
        tuple[list[str], bool, str]: The test files, whether everything
        runs, and the reason.

    Raises:
        None
    """
    found = select(repo, RULES, *changed_files(repo, RULES.base))
    return list(found.tests), found.everything, found.reason


def test_qg014_no_change_runs_nothing(repo: Path) -> None:
    """QG-014: an unchanged tree selects no test and does not run everything.

    Args:
        repo: The demo repository.

    Returns:
        None

    Raises:
        None
    """
    assert _run(repo) == ([], False, "no file changed")


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("src/pkg/defaults/options.toml", "src/pkg/defaults/options.toml changed"),
        ("src/pkg/cmd_config.py", "src/pkg/cmd_config.py changed"),
        ("tests/system/demo/run.sh", "tests/system/demo/run.sh changed"),
        ("packaging/systemd/demo-update.service", "packaging/systemd/demo-update.service changed"),
    ],
)
def test_qg014_source_helpers_and_packaging_run_everything_regression(
    repo: Path, name: str, reason: str
) -> None:
    """QG-014: the four real misses outside the tools now run every test.

    A default in a package's TOML, a command loaded by name through
    ``importlib``, a system-test script that a packaging test reads, and a
    systemd unit: none can be mapped safely, so every test runs.

    Args:
        repo: The demo repository.
        name: The changed file.
        reason: The expected reason.

    Returns:
        None

    Raises:
        None
    """
    _edit(repo, name)
    assert _run(repo) == ([], True, reason)


def test_qg014_a_tool_config_selects_the_tests_that_name_it_regression(repo: Path) -> None:
    """QG-014: the two real misses inside tools now select the outside test.

    A new command in the field kit's TOML broke the field command's test, and
    a change to the update checker's TOML broke the dependency-currency test.
    Both tests name the file by path; here, demo tools stand in for them.

    Args:
        repo: The demo repository.

    Returns:
        None

    Raises:
        None
    """
    _edit(repo, "tools/demofield/demofield.toml", '[[commands]]\nname = ["db", "export"]\n')
    tests, everything, _ = _run(repo)
    assert not everything
    assert tests == [
        ALWAYS,
        "tests/unit/test_demo_field_cmd.py",
        "tools/demofield/test_demofield_run.py",
    ]
    _git(repo, "checkout", "-q", "--", ".")
    _edit(repo, "tools/demo-updates/demo-updates.toml", "exclude-newer = 'none'\n")
    tests, everything, _ = _run(repo)
    assert not everything
    assert "tests/unit/test_demo_currency.py" in tests


def test_qg014_a_tool_module_reaches_outside_tests_through_other_tool_modules(
    repo: Path,
) -> None:
    """QG-014: a test that imports one tool module runs when another changes.

    The reports test imports the render module, which imports the changed
    format module; every module name of the tool counts.

    Args:
        repo: The demo repository.

    Returns:
        None

    Raises:
        None
    """
    _edit(repo, "tools/demoacc/demoacc_format.py", "HEIGHT = 2\n")
    _git(repo, "commit", "-q", "-am", "change a tool module")
    expected = [ALWAYS, "tests/unit/test_demo_reports.py", "tools/demoacc/test_demoacc_render.py"]
    assert _run(repo) == (expected, False, "changed files: 1; test files selected: 3")


def test_qg014_code_outside_the_tools_that_names_a_file_runs_everything(repo: Path) -> None:
    """QG-014: source code naming a tool module or a document runs every test.

    Args:
        repo: The demo repository.

    Returns:
        None

    Raises:
        None
    """
    _git(repo, "switch", "-q", "main")
    (repo / "src/pkg/field.py").write_text("import demofield_run\n", encoding="utf-8")
    _git(repo, "commit", "-q", "-am", "source uses the tool")
    _git(repo, "switch", "-q", "work")
    _git(repo, "merge", "-q", "--ff-only", "main")
    _edit(repo, "tools/demofield/demofield_run.py")
    assert _run(repo)[1:] == (True, "src/pkg/field.py names tools/demofield/demofield_run.py")
    _git(repo, "checkout", "-q", "--", ".")
    _edit(repo, "docs/api/demo-api.json", "\n")
    assert _run(repo)[1:] == (True, "src/pkg/api.py names docs/api/demo-api.json")


def test_qg014_documents_select_their_namers_or_only_the_always_list(repo: Path) -> None:
    """QG-014: a named document, one a tool reads, and an unnamed one.

    Args:
        repo: The demo repository.

    Returns:
        None

    Raises:
        None
    """
    _edit(repo, "docs/demo-guide.md")
    assert _run(repo)[0] == [ALWAYS, "tests/unit/test_demo_docs.py"]
    _edit(repo, "DEMOLOG.md")
    assert _run(repo)[0] == [
        ALWAYS,
        "tests/unit/test_demo_docs.py",
        "tools/demorel/test_demorel_notes.py",
    ]
    _git(repo, "checkout", "-q", "--", ".")
    _edit(repo, "docs/demo-notes.md")
    assert _run(repo) == ([ALWAYS], False, "changed files: 1; test files selected: 1")


def test_qg014_a_test_file_runs_alone_unless_another_file_imports_it(repo: Path) -> None:
    """QG-014: a changed test runs by itself; one that others import runs all.

    Names count as whole words, so ``latest_test_demo_alone`` in a source
    file does not name ``test_demo_alone``.

    Args:
        repo: The demo repository.

    Returns:
        None

    Raises:
        None
    """
    (repo / "tests/unit/test_demo_new.py").write_text("import json\n", encoding="utf-8")
    assert _run(repo)[0] == [ALWAYS, "tests/unit/test_demo_new.py"]
    (repo / "tests/unit/test_demo_new.py").unlink()
    _edit(repo, "tests/unit/test_demo_alone.py")
    assert _run(repo)[0] == ["tests/unit/test_demo_alone.py", ALWAYS]
    _git(repo, "checkout", "-q", "--", ".")
    _edit(repo, "tests/unit/test_demo_base.py")
    assert _run(repo)[1:] == (
        True,
        "tests/unit/test_demo_user.py imports tests/unit/test_demo_base.py",
    )


def test_qg014_deletions_renames_helpers_and_unknown_files_run_everything(repo: Path) -> None:
    """QG-014: what the rule does not know runs every test.

    Args:
        repo: The demo repository.

    Returns:
        None

    Raises:
        None
    """
    _git(repo, "mv", "tests/unit/test_demo_alone.py", "tests/unit/test_demo_moved.py")
    assert _run(repo)[1:] == (True, "tests/unit/test_demo_alone.py was deleted or renamed")
    _git(repo, "mv", "tests/unit/test_demo_moved.py", "tests/unit/test_demo_alone.py")
    _edit(repo, "tests/unit/demo_helper.py")
    assert _run(repo)[1:] == (True, "tests/unit/demo_helper.py changed")
    _git(repo, "checkout", "-q", "--", ".")
    _edit(repo, "pyproject.toml")
    assert _run(repo)[1:] == (True, "pyproject.toml changed")


def test_qg014_files_are_read_as_bytes_and_a_read_error_runs_everything(repo: Path) -> None:
    """QG-014: a Latin-1 module is searched; an unreadable one runs every test.

    Args:
        repo: The demo repository.

    Returns:
        None

    Raises:
        None
    """
    (repo / "tests/unit/test_demo_latin.py").write_bytes(b"# caf\xe9\nGUIDE = 'demo-guide.md'\n")
    _edit(repo, "docs/demo-guide.md")
    tests, everything, _ = _run(repo)
    assert "tests/unit/test_demo_latin.py" in tests
    assert not everything
    (repo / "tests/unit/broken.py").mkdir()
    assert _run(repo)[1:] == (True, f"cannot read {repo / 'tests/unit/broken.py'}")
