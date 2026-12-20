"""vakr's test-run settings match Appendix E.40 (QG-013, QG-014).

``tools/testrun`` is portable and reads its values from ``[tool.testrun]``
in ``pyproject.toml``. This test pins vakr's own values to the defaults the
blueprint records, so a change to one without the other fails. It lives here,
not beside the tool, because a copy of the tool in another project has other
values. It also checks how ``make check`` starts the test gate beside the
other gates.

Dependencies:
    testrun_config: Reads the table, on the pytest path (pyproject.toml).
    make: ``make -n`` prints the gates' commands without running them.

Example:
    $ uv run pytest tests/unit/test_testrun_defaults.py
"""

import os
import subprocess
from pathlib import Path

from testrun_config import load_config

ROOT = Path(__file__).resolve().parents[2]
GATE_COMMANDS = (
    "ruff format --check",
    "ruff check",
    "ty check",
    "check_loc.py",
    "check_version.py",
    "check_docstrings.py",
    "coverage report --fail-under=90",
    "tools/md2html/md2html.py",
    "npm run lint && npm run check:svelte && npm run format:check && npm test",
    "npm run check:api && npm run build && npm run licenses",
    "pip-audit",
    "npm audit --audit-level=high",
    "shellcheck --severity=style",
)


def test_qg013_pyproject_holds_the_appendix_e40_defaults() -> None:
    """QG-013, QG-014: the worker, wait, small-host, and mapping values of Appendix E.40.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    config = load_config(ROOT / "pyproject.toml")
    limits, rules = config.limits, config.rules
    assert (limits.min_workers, limits.max_workers) == (2, 16)
    assert (limits.sample, limits.poll, limits.max_wait) == (1, 15, 600)
    assert limits.small_host_cpus == 8  # the Architect, 2026-12-11
    assert limits.memory_per_worker == 1024 * 2**20
    assert (config.dist, rules.base) == ("worksteal", "origin/main")
    assert rules.tools == ("tools/*",)
    assert rules.documents == ("docs/**", "web/**", ".github/**", "*.md")


def test_qg014_every_always_entry_names_an_existing_test_file() -> None:
    """QG-014: a renamed architecture test cannot drop out of the ``always`` list.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    always = load_config(ROOT / "pyproject.toml").rules.always
    assert always
    assert [name for name in always if not (ROOT / name).is_file()] == []


def test_qg013_make_check_hands_the_test_gate_its_worker_count() -> None:
    """QG-013: ``make check`` runs every gate, the tests on a count fixed before they start.

    The gates run side by side. ``-k`` keeps every gate running when another
    fails, so no result hides another, and ``--output-sync`` keeps each
    gate's output in one piece. The test gate gets ``--workers``, so it never
    measures the host, or waits, while the other gates load it. Without
    ``TEST_WORKERS``, ``make check`` measures the count with
    ``testrun --print-workers`` before any gate starts.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    # The outer make's jobserver and flags must not reach this dry run.
    env = {k: v for k, v in os.environ.items() if k not in {"MAKEFLAGS", "MFLAGS", "MAKELEVEL"}}
    out = subprocess.run(
        ["make", "-n", "check", "TEST_WORKERS=3"],  # noqa: S607 - make from PATH
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    ).stdout
    assert "--print-workers" in out
    assert " -k " in out
    assert "--output-sync=target" in out
    assert "tools/testrun/testrun.py --workers 3 -- -p no:cacheprovider --cov" in out
    assert [command for command in GATE_COMMANDS if command not in out] == []
