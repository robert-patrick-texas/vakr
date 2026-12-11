"""vakr's test-run settings match Appendix E.40 (QG-013, QG-014).

``tools/testrun`` is portable and reads its values from ``[tool.testrun]``
in ``pyproject.toml``. This test pins vakr's own values to the defaults the
blueprint records, so a change to one without the other fails. It lives here,
not beside the tool, because a copy of the tool in another project has other
values.

Dependencies:
    testrun_config: Reads the table, on the pytest path (pyproject.toml).

Example:
    $ uv run pytest tests/unit/test_testrun_defaults.py
"""

from pathlib import Path

from testrun_config import load_config

ROOT = Path(__file__).resolve().parents[2]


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
    assert (limits.min_workers, limits.max_workers) == (2, 8)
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
