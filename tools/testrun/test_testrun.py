# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Tests for testrun's configuration, pytest command, and entry point (QG-013, QG-014).

The settings come from ``[tool.testrun]`` and pytest's own table, with every
unknown key and bad value refused. The pytest command spreads the run over
the chosen workers, with a plugin that lets each process exit at once. The
tool is portable, so no module imports vakr.

Dependencies:
    pytest: Test runner; ``tmp_path`` holds config files.
    testrun, testrun_config, testrun_plugin: Modules under test, on the
        pytest path.

Safety:
    Tests only write beneath ``tmp_path``; pytest itself is never started.

Example:
    $ uv run pytest tools/testrun/test_testrun.py
"""

import ast
import gc
import sys
from pathlib import Path

import pytest
import testrun
import testrun_plugin
from testrun_config import ConfigError, load_config
from testrun_select import Selection


def _config(tmp_path: Path, text: str) -> Path:
    """Write a ``pyproject.toml`` with the given tables.

    Args:
        tmp_path: The test directory.
        text: TOML text.

    Returns:
        Path: The file.

    Raises:
        None
    """
    path = tmp_path / "pyproject.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_qg013_settings_come_from_both_tables(tmp_path: Path) -> None:
    """QG-013, QG-014: thresholds from testrun's table, folders from pytest's.

    Args:
        tmp_path: The test directory.

    Returns:
        None

    Raises:
        None
    """
    path = _config(
        tmp_path,
        '[tool.testrun]\nsources = ["src"]\nmax-workers = 6\nmemory-per-worker-mib = 512\n'
        'tool-folders = ["tools/*"]\ndocuments = ["docs/**"]\ndist = "worksteal"\n'
        "small-host-cpus = 16\n"
        '[tool.pytest.ini_options]\ntestpaths = ["tests", "tools"]\n',
    )
    config = load_config(path)
    assert (config.limits.max_workers, config.limits.memory_per_worker) == (6, 512 * 2**20)
    assert (config.limits.min_workers, config.limits.max_wait) == (2, 600)
    assert config.limits.small_host_cpus == 16
    assert load_config(_config(tmp_path, "")).limits.small_host_cpus == 8
    assert config.rules.trees == ("src", "tests", "tools")
    assert (config.rules.tools, config.rules.documents) == (("tools/*",), ("docs/**",))
    assert config.rules.base == "origin/main"
    assert config.dist == "worksteal"
    assert config.with_base("HEAD").rules.base == "HEAD"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("[tool.testrun]\nmax-wait = 5\n", "unknown \\[tool.testrun\\] keys: max-wait"),
        ("[tool.testrun]\npoll-seconds = 0\n", "poll-seconds must be a positive number"),
        ("[tool.testrun]\nmin-workers = true\n", "min-workers must be a positive number"),
        ("[tool.testrun]\nmin-workers = 9\nmax-workers = 4\n", "must not exceed"),
        ("[tool.testrun]\nsmall-host-cpus = 0\n", "small-host-cpus must be a positive number"),
        ("[tool.testrun]\nsmall-host-cpus = 8.5\n", "small-host-cpus must be a whole number"),
        ("[tool.testrun]\nalways = 'test_a.py'\n", "always must be a list of strings"),
        ("[tool.testrun]\nfull = ['uv.lock']\n", "unknown \\[tool.testrun\\] keys: full"),
        ("[tool.testrun\n", "pyproject.toml"),
    ],
)
def test_qg013_bad_settings_are_refused(tmp_path: Path, text: str, message: str) -> None:
    """QG-013: an unknown key or a bad value is an error, never a silent default.

    Args:
        tmp_path: The test directory.
        text: The bad TOML.
        message: Expected error text.

    Returns:
        None

    Raises:
        None
    """
    with pytest.raises(ConfigError, match=message):
        load_config(_config(tmp_path, text))


def test_qg013_the_command_spreads_over_workers_and_keeps_pytest_arguments(
    tmp_path: Path,
) -> None:
    """QG-013: several workers use xdist; one worker runs without it.

    Args:
        tmp_path: Holds the config file.

    Returns:
        None

    Raises:
        None
    """
    config = load_config(_config(tmp_path, '[tool.testrun]\ndist = "worksteal"\n'))
    some = Selection(("tests/unit/test_a.py",), everything=False, reason="")
    every = Selection((), everything=True, reason="")
    base = [sys.executable, "-m", "pytest", "-p", "testrun_plugin"]
    many = testrun.command(8, config, every, ["--cov"])
    assert many == [*base, "-n", "8", "--dist", config.dist, "--cov"]
    one = testrun.command(1, config, some, ["-x"])
    assert one == [*base, "-n", "0", "-x", "tests/unit/test_a.py"]


def test_qg013_the_plugin_freezes_the_garbage_collector_at_exit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """QG-013: each pytest process skips the garbage collection at exit, about 1.4 s.

    Args:
        monkeypatch: Records the exit handler instead of registering it.

    Returns:
        None

    Raises:
        None
    """
    registered: list[object] = []
    monkeypatch.setattr(testrun_plugin.atexit, "register", registered.append)
    testrun_plugin.pytest_configure()
    assert registered == [gc.freeze]


def test_qg014_workers_never_outnumber_the_selected_files(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """QG-014: two selected test files start two workers, not eight.

    Args:
        tmp_path: Holds the config file.
        capsys: Reads the log lines.
        monkeypatch: Fakes the selection, the host, and pytest.

    Returns:
        None

    Raises:
        None
    """
    picked = Selection(("tests/test_a.py", "tests/test_b.py"), everything=False, reason="two")
    started: list[list[str]] = []
    monkeypatch.setattr(testrun, "_changed", lambda *_args: picked)
    monkeypatch.setattr(testrun, "wait_for_workers", lambda *_args: 8)
    monkeypatch.setattr(testrun.subprocess, "call", lambda argv: started.append(argv) or 0)
    assert testrun.main(["--config", str(_config(tmp_path, "")), "--changed"]) == 0
    assert started[0][5:7] == ["-n", "2"]
    assert capsys.readouterr().err.splitlines()[-1] == (
        "testrun: 2 workers: one for each selected test file"
    )


@pytest.mark.parametrize(("given", "printed"), [([], "3\n"), (["--workers", "5"], "5\n")])
def test_qg013_print_workers_prints_the_count_and_runs_no_test(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    given: list[str],
    printed: str,
) -> None:
    """QG-013: ``--print-workers`` writes only the count to stdout and starts no pytest.

    ``make check`` reads the count this way before it starts the other gates,
    so they cannot make the host look busy to the tests.

    Args:
        tmp_path: Holds the config file.
        capsys: Reads stdout.
        monkeypatch: Fakes the host and pytest.
        given: Extra command-line options.
        printed: The expected stdout.

    Returns:
        None

    Raises:
        None
    """
    started: list[list[str]] = []
    monkeypatch.setattr(testrun, "wait_for_workers", lambda *_args: 3)
    monkeypatch.setattr(testrun.subprocess, "call", lambda argv: started.append(argv) or 0)
    argv = ["--config", str(_config(tmp_path, "")), "--print-workers", *given]
    assert testrun.main(argv) == 0
    assert capsys.readouterr().out == printed
    assert started == []


def test_qg013_ctrl_c_during_the_wait_exits_130_without_a_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """QG-013: an interrupted wait prints one line and exits with status 130.

    Args:
        tmp_path: Holds the config file.
        capsys: Reads the log line.
        monkeypatch: Interrupts the wait.

    Returns:
        None

    Raises:
        None
    """

    def interrupt(*_args: object) -> int:
        """Stop as Ctrl-C does.

        Args:
            *_args: Ignored.

        Returns:
            int: Never returns.

        Raises:
            KeyboardInterrupt: Always.
        """
        raise KeyboardInterrupt

    monkeypatch.setattr(testrun, "wait_for_workers", interrupt)
    assert testrun.main(["--config", str(_config(tmp_path, ""))]) == 130
    assert capsys.readouterr().err == "testrun: interrupted\n"


def test_qg014_main_runs_nothing_when_nothing_changed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """QG-014: no change logs the reason and exits 0 without starting pytest.

    Args:
        tmp_path: The test directory.
        capsys: Reads the log line.
        monkeypatch: Replaces the selection so no git repository is needed.

    Returns:
        None

    Raises:
        None
    """
    path = _config(tmp_path, '[tool.testrun]\nbase = "main"\n')
    monkeypatch.setattr(testrun, "changed_files", lambda _repo, _base: (set(), set()))
    assert testrun.main(["--config", str(path), "--changed"]) == 0
    assert capsys.readouterr().err == "testrun: no file changed\n"


def test_qg013_main_reports_a_config_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """QG-013: a bad config exits 2 with one error line.

    Args:
        tmp_path: The test directory.
        capsys: Reads the log line.

    Returns:
        None

    Raises:
        None
    """
    path = _config(tmp_path, "[tool.testrun]\nworkers = 3\n")
    assert testrun.main(["--config", str(path)]) == 2
    assert "unknown [tool.testrun] keys: workers" in capsys.readouterr().err


def test_qg014_main_reports_a_git_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """QG-014: an unknown base ref exits 2 with git's own message.

    Args:
        tmp_path: The test directory, which is no git repository.
        capsys: Reads the log line.

    Returns:
        None

    Raises:
        None
    """
    path = _config(tmp_path, '[tool.testrun]\nbase = "no-such-ref"\n')
    assert testrun.main(["--config", str(path), "--changed"]) == 2
    assert capsys.readouterr().err.startswith("testrun: error: git failed: fatal:")


def test_qg013_main_asks_for_a_count_when_the_host_cannot_be_measured(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """QG-013: without ``/proc`` the run stops and asks for ``--workers``.

    Args:
        tmp_path: The test directory.
        capsys: Reads the log line.
        monkeypatch: Makes the measurement fail.

    Returns:
        None

    Raises:
        None
    """

    def no_proc(*_args: object) -> int:
        """Fail as a host without ``/proc`` does.

        Args:
            *_args: Ignored.

        Returns:
            int: Never returns.

        Raises:
            OSError: Always.
        """
        raise OSError("no /proc/stat")

    monkeypatch.setattr(testrun, "wait_for_workers", no_proc)
    assert testrun.main(["--config", str(_config(tmp_path, ""))]) == 2
    assert "cannot measure the host (no /proc/stat); give the count with --workers" in (
        capsys.readouterr().err
    )


def test_qg013_the_tool_imports_nothing_from_vakr() -> None:
    """QG-013: the tool is portable: no module imports vakr (blueprint 29.1, rule 1).

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    for path in Path(__file__).parent.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
        names += [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
        assert not [n for n in names if n == "vakr" or n.startswith("vakr.")], path.name
