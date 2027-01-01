# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Tests of ``longtests.toml`` and of the record's lines (QG-016, section 29, E.93).

A typo in the map must stop the tool: an area whose test does not exist would let a
change pass without a word. vakr's own map has its test in ``tests/unit``.

Dependencies:
    pytest: Parametrisation; the ``lab`` fixture comes from ``conftest.py``.

Safety:
    Writes only beneath ``tmp_path``.

Example:
    $ uv run pytest tools/longtests/test_longtests_config.py
"""

import doctest
import importlib
import json
from pathlib import Path
from typing import Any

import longtests
import pytest
from longtests_config import ConfigError, load_config
from longtests_record import Run, append, parse, read

HERE = Path(longtests.__file__).parent


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ('work = "out"', 'wrok = "out"', "unknown keys: wrok"),
        ('size = "release"', 'size = "huge"', "size must be one of quick, release, night"),
        ('tests = ["pair"]', 'tests = ["pear"]', "unknown test: pear"),
        ('tests = ["pair"]', 'tests = "all"', "tests must be a list"),
        ('tests = ["pair"]\n', "", "tests must be a list"),
        ('size = "quick"', 'size = "tiny"', "unknown size: tiny"),
        ('paths = ["python.txt"]', "paths = []", "paths must not be empty"),
        ('paths = ["python.txt"]', "", "paths must be a list"),
        ('name = "pages"', "", "name must be a non-empty string"),
        ('sizes = ["quick", "release", "night"]\n\n', 'sizes = ["big"]\n', "unknown size: big"),
        ("{package};", "{PARTNER};", r"no \[needs.PARTNER\] table"),
        ("{package};", "{package;", r"\[tests.pair\]: command"),
        ("{size} {package};", "{size};", r"\[tests.pair\]: command has no {package}"),
        ("{size} {package};", "{package};", r"\[tests.pair\]: command has no {size}"),
        ('lock = "app.lock"', "", "lock must be a non-empty string"),
        ('what = "two nodes"', "what = 1", "what must be a non-empty string"),
        ("[[areas]]", "[areas", "cannot read it"),
    ],
)
def test_qg016_a_mistake_in_the_file_stops_the_tool(
    lab: Any, old: str, new: str, message: str
) -> None:
    """Each mistake is an error that names the place.

    Args:
        lab: The repository with a valid file.
        old: Text of the valid file.
        new: What a person typed in its place, the first time it occurs.
        message: Part of the error.

    Returns:
        None

    Raises:
        None
    """
    path = lab.root / "longtests.toml"
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    with pytest.raises(ConfigError, match=message):
        load_config(path)
    assert longtests.main(["--config", str(path), "--root", str(lab.root), "due"]) == 2


def test_qg016_fetch_and_file_go_together(lab: Any) -> None:
    """A fetched file without a place would never be found.

    Args:
        lab: The repository.

    Returns:
        None

    Raises:
        None
    """
    path = lab.root / "longtests.toml"
    with path.open("a", encoding="utf-8") as handle:
        handle.write('[needs.X]\nwhat = "x"\nfetch = ["true"]\n')
    with pytest.raises(ConfigError, match="fetch and file go together"):
        load_config(path)


def test_qg016_the_record_keeps_each_run_on_a_line_of_its_own(tmp_path: Path) -> None:
    """Also after a torn line, which voids the runs before it and nothing after it.

    Args:
        tmp_path: pytest's folder.

    Returns:
        None

    Raises:
        None
    """
    path = tmp_path / "record.jsonl"
    assert read(path) == ([], 0)
    run = Run("a", "release", "c" * 40, "pass", "2027-01-01T01:00:00+00:00", 5, "d", "l", "x")
    append(path, run)
    append(path, run)
    assert read(path) == ([run, run], 0)
    path.write_text(path.read_text(encoding="utf-8")[:-20], encoding="utf-8")
    append(path, run)
    assert read(path) == ([run], 2)


@pytest.mark.parametrize(
    "change",
    [{"result": "maybe"}, {"start": "yesterday"}, {"start": "2027-01-01T01:00:00"}, {"more": 1}],
)
def test_qg016_a_line_with_another_form_is_not_a_run(change: dict[str, Any]) -> None:
    """A line of another version of the tool, or one that a person edited.

    Args:
        change: What differs from a run.

    Returns:
        None

    Raises:
        None
    """
    good = {"test": "a", "size": "release", "commit": "c", "result": "pass", "seconds": 1,
            "start": "2027-01-01T01:00:00+00:00", "package": "d", "log": "l",
            "command": "x"}  # fmt: skip
    assert len(parse([json.dumps(good)])[0]) == 1
    assert parse([json.dumps(good), json.dumps({**good, **change})]) == ([], 2)
    assert parse([json.dumps(good), "[]"]) == ([], 2)


@pytest.mark.parametrize("module", sorted(p.stem for p in HERE.glob("longtests*.py")))
def test_documented_examples_hold(module: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every ``>>>`` example in the modules' docstrings is true.

    Args:
        module: One module of the tool.
        monkeypatch: Moves to the repository root, where the examples' paths start.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.chdir(HERE.parents[1])
    assert doctest.testmod(importlib.import_module(module)).failed == 0
