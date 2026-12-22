# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Tests of the bundled runtime in the SBOM (SEC-017, QG-008).

A release that bundles CPython ships the libraries linked into it. The
interpreter says which it holds; the SBOM lists each with its licence and
the identifiers a scanner matches, and the build stops on a library that has
no licence entry.

Dependencies:
    pytest; test_sbom: The command's input files.

Example:
    $ uv run pytest tools/sbom
"""

import json
import platform
import sqlite3
import ssl
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import sbom
import sbom_runtime
from sbom_licenses import PolicyError
from sbom_runtime import check_runtime, components, identifiers, libraries
from test_sbom import write_inputs


def runtime_inputs(tmp_path: Path, licences: dict[str, str]) -> list[str]:
    """Write the build's inputs with a runtime table, and name each entry as copyright.

    Args:
        tmp_path: Per-test directory.
        licences: The allow list's ``runtime`` table.

    Returns:
        list[str]: The ``build --runtime`` command's arguments.

    Raises:
        OSError: If a file cannot be written.
    """
    arguments = write_inputs(tmp_path, "tomlkit")
    policy = {"shipped": ["MIT"], "declared": {}, "runtime": licences}
    (tmp_path / "policy.json").write_text(json.dumps(policy))
    (tmp_path / "copyright").write_text("\n".join(["tomlkit", *licences]))
    return [*arguments, "--runtime"]


def test_sec_017_the_interpreter_states_its_own_libraries() -> None:
    """SEC-017: the running interpreter comes first, with the versions its modules state.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If a library or its version is lost.
    """
    found = libraries()
    assert next(iter(found.items())) == ("cpython", platform.python_version())
    assert found["sqlite"] == sqlite3.sqlite_version
    assert f" {found['openssl']} " in ssl.OPENSSL_VERSION
    assert [found[name] for name in ("bzip2", "libffi", "xz")] == [None] * 3


@pytest.mark.parametrize(
    ("name", "stated", "version"),
    [
        ("openssl", "OpenSSL 3.0.13 30 Jan 2024", "3.0.13"),
        ("openssl", "OpenSSL 1.1.1w  11 Sep 2023", "1.1.1w"),
        ("expat", "expat_2.6.1", "2.6.1"),
        ("ncurses", (6, 4, 20230101), "6.4"),
        ("pip", lambda: "25.1", "25.1"),
    ],
)
def test_sec_017_a_version_is_read_from_what_a_module_states(
    monkeypatch: pytest.MonkeyPatch, name: str, stated: Any, version: str
) -> None:
    """SEC-017: a text, a tuple or a function gives the version alone.

    Args:
        monkeypatch: Replaces the table of modules and the import.
        name: The library.
        stated: What its module holds.
        version: The version it means.

    Returns:
        None

    Raises:
        AssertionError: If another version is read.
    """
    monkeypatch.setattr(sbom_runtime, "STATED", {name: ("module", "attribute")})
    monkeypatch.setattr(sbom_runtime, "_linked", set)
    holder = SimpleNamespace(attribute=stated)
    monkeypatch.setattr(sbom_runtime.importlib, "import_module", lambda _name: holder)
    assert libraries()[name] == version


@pytest.mark.parametrize(
    ("name", "stated"),
    [("openssl", "LibreSSL 4.0.0"), ("zlib", "1.3.1.zlib-ng"), ("sqlite", None)],
)
def test_sec_017_another_library_or_no_version_stops_the_build(
    monkeypatch: pytest.MonkeyPatch, name: str, stated: str | None
) -> None:
    """SEC-017: a library that stands in for the named one never gets its identifiers.

    Args:
        monkeypatch: Replaces the table of modules and the import.
        name: The library the module is expected to hold.
        stated: What the module states instead.

    Returns:
        None

    Raises:
        AssertionError: If it is listed under the wrong name, or with no version.
    """
    monkeypatch.setattr(sbom_runtime, "STATED", {name: ("module", "attribute")})
    monkeypatch.setattr(sbom_runtime, "_linked", set)
    holder = SimpleNamespace(attribute=stated)
    monkeypatch.setattr(sbom_runtime.importlib, "import_module", lambda _name: holder)
    with pytest.raises(PolicyError, match=f"{name}: the interpreter states"):
        libraries()


def test_sec_017_a_library_the_tool_does_not_know_stops_the_build(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SEC-017: the interpreter's build flags name each library, so a new one is never silent.

    Args:
        monkeypatch: Replaces the flags the interpreter records.

    Returns:
        None

    Raises:
        AssertionError: If a new library passes, or one of a module that is not there counts.
    """
    flags = {"MODULE_ZLIB_LDFLAGS": "-L/lib -lz -lm", "MODULE__NOT_THERE_LDFLAGS": "-lgone"}
    monkeypatch.setattr(sbom_runtime.sysconfig, "get_config_vars", lambda: flags)
    monkeypatch.setattr(sbom_runtime, "STATED", {})
    assert list(libraries()) == ["cpython", "zlib"]
    flags["MODULE__SSL_LDFLAGS"] = "-lssl -lbrandnew"
    with pytest.raises(PolicyError, match="brandnew: a library that _ssl links"):
        libraries()
    flags.clear()
    with pytest.raises(PolicyError, match="no record"):
        libraries()


def test_sec_017_a_module_written_in_python_brings_no_library(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SEC-017: ``decimal`` also states a libmpdec version when its plain Python form runs.

    Args:
        monkeypatch: Hides the C module, as a build without it does.

    Returns:
        None

    Raises:
        AssertionError: If the SBOM lists a library that the interpreter does not hold.
    """
    for name in ("decimal", "_decimal"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setitem(sys.modules, "_decimal", None)
    monkeypatch.setattr(sbom_runtime, "_linked", set)
    assert "mpdecimal" not in libraries()


def test_sec_017_a_scanner_can_match_each_part() -> None:
    """SEC-017: a purl for each part, and a CPE only with a version and a name in NVD.

    A CPE without a version would match every flaw the project ever had.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If an identifier is wrong, or claims a version not stated.
    """
    assert identifiers("cpython", "3.13.1") == {
        "purl": "pkg:generic/cpython@3.13.1",
        "cpe": "cpe:2.3:a:python:python:3.13.1:*:*:*:*:*:*:*",
    }
    assert identifiers("pip", "25.1") == {"purl": "pkg:pypi/pip@25.1"}
    assert identifiers("mpdecimal", "2.5.1") == {"purl": "pkg:generic/mpdecimal@2.5.1"}
    assert identifiers("xz", None) == {"purl": "pkg:generic/xz"}
    [python, xz] = components(
        {"cpython": "3.13.1", "xz": None}, {"cpython": "PSF-2.0", "xz": "0BSD"}
    )
    assert python["type"] == "application"
    assert "version" not in xz
    assert xz["licenses"] == [{"license": {"id": "0BSD"}}]


def test_qg_008_each_part_needs_a_licence_and_its_name_in_the_copyright_file() -> None:
    """QG-008: a part with no entry, an entry with no part, and a part not named are problems.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If a problem is missed, or its line does not name the part.
    """
    licences = {"cpython": "PSF-2.0", "zlib": "Zlib"}
    assert check_runtime(["cpython", "zlib"], licences, "cpython, zlib") == []
    assert check_runtime(["cpython", "zstd"], licences, "cpython, zlib") == [
        "zstd: in the runtime, with no licence in the allow list's runtime table",
        "zlib: has a runtime licence, but the runtime does not state it",
        "zstd: in the runtime but not named in the copyright file",
    ]


def test_qg_008_check_holds_the_runtime_table_to_the_copyright_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """QG-008: ``check``, which ``make check`` runs, finds an entry the copyright file lacks.

    The entries need not match the interpreter that runs ``check``: it is not the one shipped.

    Args:
        tmp_path: Per-test directory.
        capsys: Captures the report.

    Returns:
        None

    Raises:
        AssertionError: If the missing name waits for the package build.
    """
    arguments = runtime_inputs(tmp_path, {"some-library": "MIT", "zlib": "Zlib"})
    check = ["check", *arguments[1:3], *arguments[7:11]]
    assert sbom.main(check) == 0
    (tmp_path / "copyright").write_text("tomlkit some-library")
    assert sbom.main(check) == 1
    assert "zlib: in the runtime but not named" in capsys.readouterr().err


def test_sec_017_two_builds_with_the_runtime_write_the_same_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """SEC-017, QG-008: the release depends on the interpreter, and that on its libraries.

    Args:
        tmp_path: Per-test directory.
        monkeypatch: Sets SOURCE_DATE_EPOCH.
        capsys: Captures the report.

    Returns:
        None

    Raises:
        AssertionError: If two builds differ, the graph is wrong, or a library with
            no licence entry is let through.
    """
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1700000000")
    licences = dict.fromkeys(libraries(), "MIT")
    written = []
    for folder in (tmp_path / "one", tmp_path / "two"):
        folder.mkdir()
        assert sbom.main(runtime_inputs(folder, licences)) == 0
        written.append((folder / "app-sbom.cdx.json").read_bytes())
    assert written[0] == written[1]
    document = json.loads(written[0])
    refs = {part["name"]: part["bom-ref"] for part in document["components"]}
    graph = {entry["ref"]: entry["dependsOn"] for entry in document["dependencies"]}
    assert refs["cpython"] in graph["app@1.2.3"]
    assert graph[refs["cpython"]] == sorted(refs[name] for name in licences if name != "cpython")
    (tmp_path / "one" / "app-sbom.cdx.json").unlink()
    del licences["openssl"]
    assert sbom.main(runtime_inputs(tmp_path / "one", licences)) == 1
    assert not (tmp_path / "one" / "app-sbom.cdx.json").exists()
    assert "openssl: in the runtime, with no licence" in capsys.readouterr().err
