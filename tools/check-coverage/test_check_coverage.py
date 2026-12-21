# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Tests for check-coverage: the configuration, the floor, and real coverage data (QG-006).

The gate judges each critical module by its own branch figure. A module at
the floor passes, one just under it fails, a module with no branches has
nothing to miss, and a module the data does not hold fails, so a rename
cannot drop it from the gate.

Dependencies:
    pytest: Test runner; ``tmp_path`` holds the files.
    coverage: Writes real data for the end-to-end test (``python -m coverage``).
    check_coverage: Module under test, on the pytest path (pyproject.toml).

Safety:
    Tests only write beneath ``tmp_path``.

Example:
    $ uv run pytest tools/check-coverage
"""

import subprocess
import sys
from pathlib import Path

import pytest
from check_coverage import Config, load_config, main, shortfalls

MODULE = """def sign(n):
    if n < 0:
        return "negative"
    return "not negative"
"""


def _config(tmp_path: Path, body: str) -> Path:
    """Write a TOML file with the given ``[tool.check-coverage]`` body.

    Args:
        tmp_path: The test directory.
        body: The table's lines.

    Returns:
        Path: The file.

    Raises:
        None
    """
    path = tmp_path / "pyproject.toml"
    path.write_text(f"[tool.coverage.run]\nbranch = true\n\n[tool.check-coverage]\n{body}\n")
    return path


def _summary(covered: int, total: int) -> dict[str, int]:
    """Build the part of coverage.py's JSON summary that the gate reads.

    Args:
        covered: Covered branches.
        total: All branches.

    Returns:
        dict[str, int]: The summary.

    Raises:
        None
    """
    return {"covered_branches": covered, "num_branches": total}


def test_qg006_config_names_the_modules_and_the_floor(tmp_path: Path) -> None:
    """QG-006: the table gives the modules and the floor; a typo or a bad value is refused.

    Args:
        tmp_path: The test directory.

    Returns:
        None

    Raises:
        None
    """
    good = _config(tmp_path, 'fail-under = 95\nmodules = ["src/a.py", "src/b.py"]')
    assert load_config(good) == Config(("src/a.py", "src/b.py"), 95.0)
    for body, words in (
        ('fail_under = 95\nmodules = ["a.py"]', "unknown key fail_under"),
        ("fail-under = 95\nmodules = []", "modules must be a list"),
        ('fail-under = 95\nmodules = ["a.py,b.py"]', "without commas"),
        ('fail-under = 101\nmodules = ["a.py"]', "from 0 to 100"),
        ('fail-under = true\nmodules = ["a.py"]', "from 0 to 100"),
        ('fail-under = "95"\nmodules = ["a.py"]', "from 0 to 100"),
    ):
        with pytest.raises(ValueError, match=words):
            load_config(_config(tmp_path, body))


def test_qg006_each_module_is_judged_alone_by_its_branches(tmp_path: Path) -> None:
    """QG-006: 19 of 20 passes at 95%, 18 of 19 fails, no branches passes, absent fails.

    Args:
        tmp_path: Where the module paths resolve.

    Returns:
        None

    Raises:
        None
    """
    names = ("at.py", "under.py", "plain.py", "gone.py")
    config = Config(tuple(str(tmp_path / n) for n in names), 95.0)
    report = {
        str(tmp_path / "at.py"): _summary(19, 20),
        str(tmp_path / "under.py"): _summary(18, 19),
        str(tmp_path / "plain.py"): _summary(0, 0),
    }
    assert shortfalls(config, report) == [
        f"{tmp_path / 'under.py'}: branch coverage 18/19 (94.7%), under 95%",
        f"{tmp_path / 'gone.py'}: not in the coverage data (moved, renamed, or never run)",
    ]


def test_qg006_reads_the_data_coverage_wrote(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """QG-006: half the branches fails the gate, both pass; no data, or no branches, is an error.

    Args:
        tmp_path: The project: a module, a script, its configuration and data.
        monkeypatch: Runs in ``tmp_path`` with its own coverage settings.
        capsys: Captures the gate's lines.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.chdir(tmp_path)
    for name in ("COVERAGE_PROCESS_START", "COVERAGE_PROCESS_CONFIG"):
        monkeypatch.delenv(name, raising=False)  # measure only the script, as a plain run would
    config = _config(tmp_path, 'fail-under = 95\nmodules = ["sign.py"]')
    monkeypatch.setenv("COVERAGE_RCFILE", str(config))
    monkeypatch.setenv("COVERAGE_FILE", str(tmp_path / ".coverage"))
    (tmp_path / "sign.py").write_text(MODULE)
    assert main(["--config", str(config)]) == 2
    assert "No data to report" in capsys.readouterr().err
    lines_only, script = tmp_path / "lines-only.toml", tmp_path / "run.py"
    lines_only.write_text("")  # coverage.py's default: no branches
    for options, values, code, words in (
        (["--rcfile", str(lines_only)], "[1, -1]", 2, "has no branches"),
        ([], "[1]", 1, "1/2 (50.0%), under 95%"),
        ([], "[1, -1]", 0, "1 critical"),
    ):
        script.write_text(f"from sign import sign\nfor n in {values}:\n    sign(n)\n")
        subprocess.run([sys.executable, "-m", "coverage", "run", *options, str(script)], check=True)  # noqa: S603
        assert main(["--config", str(config)]) == code
        assert words in "".join(capsys.readouterr())
