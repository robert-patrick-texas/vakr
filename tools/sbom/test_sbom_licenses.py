# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Tests of the Python licence check (QG-008, SEC-017).

Each shipped Python package's licence comes from its metadata, or from a
declared entry when the metadata names none, and must pass the shipped
list of the one allow list; the copyright file must name the package.

Dependencies:
    pytest; email.message: Stand-in package metadata.

Example:
    $ uv run pytest tools/sbom
"""

import json
from email.message import Message
from importlib import metadata
from pathlib import Path
from typing import Any

import pytest
from sbom_licenses import (
    FILE_LIMIT,
    SHOWN_LIMIT,
    Policy,
    PolicyError,
    allowed,
    check_packages,
    load_policy,
    read_text,
    shown,
)
from sbom_metadata import EXPRESSION_LIMIT, metadata_licence

SHIPPED = frozenset({"MIT", "Apache-2.0", "BSD-3-Clause", "PSF-2.0"})
POLICY = Policy(SHIPPED, {"quiet": "BSD-3-Clause"})
CASES = json.loads((Path(__file__).parent / "expression-cases.json").read_text(encoding="utf-8"))
"""The expression rule's cases, which the npm check's test runs too."""


def meta(**fields: Any) -> Any:
    """Return package metadata with the given fields.

    Args:
        **fields: Field name (``_`` for ``-``) to a value, or a list for a repeated field.

    Returns:
        Any: The metadata, an ``email.message.Message`` as importlib returns.

    Raises:
        None
    """
    message = Message()
    for key, value in fields.items():
        for item in value if isinstance(value, list) else [value]:
            message[key.replace("_", "-")] = item
    return message


def reader(table: dict[str, Message]) -> Any:
    """Return a metadata reader over a table, raising as importlib does for others.

    Args:
        table: Package name to metadata.

    Returns:
        Any: A function from a name to its metadata.

    Raises:
        None
    """

    def read(name: str) -> Message:
        """Return a package's metadata.

        Args:
            name: Package name.

        Returns:
            Message: Its metadata.

        Raises:
            metadata.PackageNotFoundError: If the table has no such package.
        """
        if name not in table:
            raise metadata.PackageNotFoundError(name)
        return table[name]

    return read


@pytest.mark.parametrize(("expression", "expected"), [tuple(case) for case in CASES["cases"]])
def test_qg_008_expression_rule_matches_the_npm_check(
    expression: str | None, expected: bool
) -> None:
    """QG-008: a choice passes on one allowed term; AND and WITH need every term allowed.

    The npm check's test runs the same cases, from ``expression-cases.json``.

    Args:
        expression: SPDX expression.
        expected: Whether it passes the cases' accepted list.

    Returns:
        None

    Raises:
        AssertionError: If the rule gives another answer.
    """
    assert allowed(expression, frozenset(CASES["accepted"])) is expected


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"License_Expression": "MIT", "License": "BSD"}, "MIT"),
        ({"License": "BSD-3-Clause"}, "BSD-3-Clause"),
        ({"License": "MIT License", "Classifier": "License :: OSI Approved :: MIT License"}, "MIT"),
        ({"License": "MIT License"}, None),
        ({"License": "x" * (EXPRESSION_LIMIT + 1)}, None),
        ({"License": "Permission is granted\nto anyone"}, None),
        ({"Classifier": ["License :: OSI Approved :: MIT License", "Topic :: Utilities"]}, "MIT"),
        ({"Classifier": "License :: OSI Approved :: BSD License"}, None),
        (
            {"Classifier": ["License :: OSI Approved :: MIT License", "License :: Other"]},
            None,
        ),
        ({}, None),
    ],
)
def test_qg_008_licence_comes_from_expression_then_field_then_one_classifier(
    fields: dict[str, Any], expected: str | None
) -> None:
    """QG-008: PEP 639's expression wins; long licence text and ambiguous classifiers name none.

    Args:
        fields: Metadata fields.
        expected: The licence read, or None.

    Returns:
        None

    Raises:
        AssertionError: If the wrong source is read.
    """
    assert metadata_licence(meta(**fields)) == expected


def test_qg_008_every_problem_names_the_package() -> None:
    """QG-008: refused, missing, uninstalled, stale-declared, and unnamed packages each fail.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If a problem is missed or a licence is reported wrongly.
    """
    table = {
        "good": meta(License_Expression="MIT"),
        "typing-extensions": meta(License_Expression="PSF-2.0"),
        "copyleft": meta(License_Expression="GPL-3.0-only"),
        "silent": meta(),
        "quiet": meta(),
    }
    policy = Policy(SHIPPED, {"quiet": "BSD-3-Clause", "gone": "MIT", "good": "MIT"})
    shipped = [(n, "1") for n in ("good", "typing-extensions", "copyleft", "silent", "quiet")]
    copyright_text = "Files: good* typing_extensions*\nquiet (the quieter one)"
    licences, problems = check_packages(
        [*shipped, ("absent", "2")], policy, copyright_text, reader(table)
    )
    assert licences == {"typing-extensions": "PSF-2.0", "quiet": "BSD-3-Clause"}
    assert problems == [
        "good@1: metadata now says MIT; check its declared entry",
        "copyleft@1: licence GPL-3.0-only is not allowed",
        "copyleft@1: shipped but not named in the copyright file",
        "silent@1: licence missing is not allowed",
        "silent@1: shipped but not named in the copyright file",
        "absent@2: not installed here, so its licence cannot be read",
        "absent@2: shipped but not named in the copyright file",
        "gone: declared but not shipped",
    ]


def test_qg_008_free_text_gives_way_to_the_classifier_or_a_declared_entry() -> None:
    """QG-008: ``License: MIT License`` reads its classifier; ``License: BSD`` takes an entry.

    A declared entry holds only while the metadata says what the entry records.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If free text stops a package that has a way out, or a change is missed.
    """
    mit = meta(License="MIT License", Classifier="License :: OSI Approved :: MIT License")
    table = {"mitpkg": mit, "oldpkg": meta(License="BSD"), "words": meta(License="See file")}
    policy = Policy(SHIPPED, {"oldpkg": "BSD-3-Clause", "words": "MIT"}, {"oldpkg": "BSD"})
    shipped = [("mitpkg", "2.0"), ("oldpkg", "1.0"), ("words", "1")]
    licences, problems = check_packages(shipped, policy, None, reader(table))
    assert licences == {"mitpkg": "MIT", "oldpkg": "BSD-3-Clause"}
    assert problems == ["words@1: metadata now says See file; check its declared entry"]
    table["oldpkg"] = meta(License="GPL-3.0-only")
    _, problems = check_packages([("oldpkg", "1.1")], policy, None, reader(table))
    assert problems[0] == "oldpkg@1.1: metadata now says GPL-3.0-only; check its declared entry"
    _, problems = check_packages([("words", "1")], Policy(SHIPPED, {}), None, reader(table))
    assert problems == ["words@1: licence See file is not allowed"]


def test_qg_008_copyright_names_a_package_as_a_whole_word() -> None:
    """QG-008: "rich" inside "richer" or "rich-text" does not name the package rich.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If a part of a word counts as the name.
    """
    read = reader({"rich": meta(License_Expression="MIT")})
    policy = Policy(SHIPPED, {})
    for text, named in [("richer rich-text", False), ("textual and Rich, the UI", True)]:
        _, problems = check_packages([("rich", "1")], policy, text, read)
        assert (not problems) is named
    assert check_packages([("rich", "1")], policy, None, read)[1] == []


def test_sec_017_untrusted_text_is_cut_and_printable() -> None:
    """SEC-017: a name or licence from metadata is shown on one line, at most SHOWN_LIMIT long.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If control characters or long text reach a message.
    """
    licence = "X\x1b[31m" + "y" * 500
    _, problems = check_packages(
        [("evil", "1")], POLICY, None, reader({"evil": meta(License_Expression=licence)})
    )
    assert "\x1b" not in problems[0]
    assert len(problems[0]) < SHOWN_LIMIT + 60
    assert shown("a\nb") == "a?b"


def test_qg_008_allow_list_file_is_validated(tmp_path: Path) -> None:
    """QG-008: the allow list loads, and a malformed one stops the check.

    Args:
        tmp_path: Per-test directory.

    Returns:
        None

    Raises:
        AssertionError: If a bad file loads or a good one does not.
    """
    path = tmp_path / "licenses.json"
    path.write_text(json.dumps({"shipped": ["MIT"], "tools": ["MPL-2.0"], "declared": {}}))
    policy = load_policy(path)
    assert policy.shipped == {"MIT"}
    assert policy.declared == {}
    entry = {"licence": "BSD-3-Clause", "metadata": "BSD"}
    path.write_text(json.dumps({"shipped": ["MIT"], "declared": {"a": "MIT", "b": entry}}))
    policy = load_policy(path)
    assert policy.runtime == {}
    assert (policy.declared, policy.said) == ({"a": "MIT", "b": "BSD-3-Clause"}, {"b": "BSD"})
    for bad in [
        "[]",
        '{"shipped": "MIT", "tools": []}',
        '{"shipped": [], "tools": [], "declared": []}',
        '{"shipped": [], "declared": {"b": {"licence": "MIT"}}}',
        '{"shipped": [], "declared": {"b": {"licence": "MIT", "metadata": ""}}}',
        '{"shipped": [], "runtime": ["zlib"]}',
        '{"shipped": [], "runtime": {"zlib": "zlib License"}}',
        "{",
    ]:
        path.write_text(bad)
        with pytest.raises(PolicyError):
            load_policy(path)
    with pytest.raises(PolicyError, match="cannot read"):
        load_policy(tmp_path / "absent.json")


def test_qg_008_an_input_larger_than_the_limit_is_refused(tmp_path: Path) -> None:
    """QG-008: every input is read with a size bound.

    Args:
        tmp_path: Per-test directory.

    Returns:
        None

    Raises:
        AssertionError: If an oversized file is read.
    """
    path = tmp_path / "big.json"
    with path.open("wb") as handle:
        handle.truncate(FILE_LIMIT + 1)
    with pytest.raises(PolicyError, match="larger than"):
        read_text(path)


def test_qg_008_vakr_allow_list_is_the_one_both_checks_read() -> None:
    """QG-008: packaging/licenses.json loads, and its declared entries are shipped licences.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If the shared file is malformed or declares a refused licence.
    """
    policy = load_policy(Path(__file__).parents[2] / "packaging/licenses.json")
    assert {"MIT", "Apache-2.0", "BSD-3-Clause"} <= policy.shipped
    assert all(allowed(licence, policy.shipped) for licence in policy.declared.values())
