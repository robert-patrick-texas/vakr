# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Tests of the release SBOM and the command line (SEC-017, QG-011, QG-008).

The release's SBOM joins uv's export of the shipped Python packages, with
each licence added, and npm's SBOM cut to the packages the web UI bundles,
under the release as the root component. It is the same for two builds of
one commit, and names no local path.

Dependencies:
    pytest; json: Small CycloneDX documents written under ``tmp_path``.

Example:
    $ uv run pytest tools/sbom
"""

import json
from pathlib import Path
from typing import Any

import pytest
import sbom
from sbom_bom import COMPONENT_LIMIT, licence_entry, local_paths, merge, read_bom, read_bundled
from sbom_licenses import PolicyError

ROOT = {"name": "app", "version": "1.2.3", "license": "Apache-2.0", "epoch": "1700000000"}


def python_bom(*names: str) -> dict[str, Any]:
    """Return a uv-like CycloneDX export of Python packages.

    Args:
        *names: Package names, each at version 1.0.

    Returns:
        dict[str, Any]: The document, its root depending on every package.

    Raises:
        None
    """
    refs = [f"{name}-{i}@1.0" for i, name in enumerate(names, 2)]
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": "urn:uuid:random-one",
        "metadata": {
            "timestamp": "2026-01-01T00:00:00.123Z",
            "tools": [{"vendor": "Astral Software Inc.", "name": "uv", "version": "9"}],
            "component": {"type": "library", "bom-ref": "app-1", "name": "app"},
        },
        "components": [
            {"type": "library", "bom-ref": ref, "name": name, "version": "1.0"}
            for ref, name in zip(refs, names, strict=True)
        ],
        "dependencies": [{"ref": "app-1", "dependsOn": refs}, *({"ref": r} for r in refs)],
    }


def npm_bom() -> dict[str, Any]:
    """Return an npm-like SBOM: two bundled packages, one build tool.

    Args:
        None

    Returns:
        dict[str, Any]: The document.

    Raises:
        None
    """
    component = {"type": "library", "version": "2", "licenses": [{"license": {"id": "MIT"}}]}
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "metadata": {
            "tools": [{"vendor": "npm", "name": "cli", "version": "11"}],
            "component": {"bom-ref": "web@0.0.0", "name": "web", "description": "/home/x"},
        },
        "components": [
            {**component, "bom-ref": "ui@2", "name": "ui"},
            {**component, "bom-ref": "lib@2", "name": "lib"},
            {**component, "bom-ref": "lint@2", "name": "lint"},
        ],
        "dependencies": [
            {"ref": "web@0.0.0", "dependsOn": ["ui@2", "lint@2"]},
            {"ref": "ui@2", "dependsOn": ["lib@2"]},
            {"ref": "lint@2", "dependsOn": ["ui@2"]},
        ],
    }


def test_sec_017_merge_keeps_bundled_npm_packages_and_adds_python_licences() -> None:
    """SEC-017: one document, the release as root, only what the build ships.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If a build tool is listed, a licence is lost, or the graph is wrong.
    """
    licences = {"tomlkit": "MIT", "crypto": "Apache-2.0 OR BSD-3-Clause"}
    bom = merge(python_bom("tomlkit", "crypto"), npm_bom(), ["ui", "lib"], licences, ROOT)
    assert [c["name"] for c in bom["components"]] == ["tomlkit", "crypto", "ui", "lib"]
    assert bom["components"][0]["licenses"] == [{"license": {"id": "MIT"}}]
    assert bom["components"][1]["licenses"] == [{"expression": "Apache-2.0 OR BSD-3-Clause"}]
    assert bom["metadata"]["component"] == {
        "type": "application",
        "bom-ref": "app@1.2.3",
        "name": "app",
        "version": "1.2.3",
        "licenses": [{"license": {"id": "Apache-2.0"}}],
    }
    graph = {entry["ref"]: entry["dependsOn"] for entry in bom["dependencies"]}
    assert graph["app@1.2.3"] == ["crypto-3@1.0", "tomlkit-2@1.0", "ui@2"]
    assert graph["ui@2"] == ["lib@2"]
    assert "lint@2" not in graph
    assert [tool["name"] for tool in bom["metadata"]["tools"]] == ["uv", "cli"]


def test_sec_017_two_builds_of_one_commit_write_the_same_sbom() -> None:
    """SEC-017: the date is SOURCE_DATE_EPOCH's and the serial number follows from it.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If the document depends on when or where it was written.
    """
    first = merge(python_bom("a"), npm_bom(), [], {"a": "MIT"}, ROOT)
    assert first == merge(python_bom("a"), npm_bom(), [], {"a": "MIT"}, ROOT)
    assert first["metadata"]["timestamp"] == "2023-11-14T22:13:20Z"
    assert first["serialNumber"].startswith("urn:uuid:")
    assert (
        first["serialNumber"]
        != merge(python_bom("a"), npm_bom(), [], {}, ROOT | {"epoch": "1"})["serialNumber"]
    )


def test_sec_017_merge_refuses_mixed_versions_and_shared_references() -> None:
    """SEC-017: two CycloneDX versions, a shared bom-ref, or a bundled package lost stop the build.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If a broken document is written.
    """
    with pytest.raises(PolicyError, match="different CycloneDX versions"):
        merge(python_bom("a"), npm_bom() | {"specVersion": "1.6"}, [], {}, ROOT)
    python = python_bom("ui")
    python["components"][0]["bom-ref"] = "ui@2"
    with pytest.raises(PolicyError, match="share a bom-ref"):
        merge(python, npm_bom(), ["ui"], {}, ROOT)
    with pytest.raises(PolicyError, match="lacks bundled packages: gone"):
        merge(python_bom("a"), npm_bom(), ["ui", "gone"], {}, ROOT)


def test_sec_017_local_paths_are_found_anywhere() -> None:
    """SEC-017: an absolute, home, Windows, or file: path is found at any depth.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If a local path or a URL is misjudged.
    """
    document = {
        "a": ["/home/user/x", {"b": "~/x", "c": "C:\\build"}],
        "d": "file:../web",
        "e": ["https://registry.npmjs.org/x", "pkg:pypi/x@1", "reads a file: text", "and/or"],
        "f": ["pkg:pypi/vakr@1?vcs_url=file:///build/src", "built in /build/src/vakr"],
    }
    assert local_paths(document) == [
        "/home/user/x", "~/x", "C:\\build", "file:../web",
        "pkg:pypi/vakr@1?vcs_url=file:///build/src", "built in /build/src/vakr",
    ]  # fmt: skip
    assert licence_entry("(MIT)") == [{"expression": "(MIT)"}]


def test_sec_017_inputs_must_be_bounded_cyclonedx(tmp_path: Path) -> None:
    """SEC-017: a document that is not CycloneDX, too large a list, or no bundled list is refused.

    Args:
        tmp_path: Per-test directory.

    Returns:
        None

    Raises:
        AssertionError: If a bad input is read.
    """
    path = tmp_path / "bom.json"
    for content, message in [
        ("{", "invalid JSON"),
        ('{"bomFormat": "SPDX"}', "not a CycloneDX"),
        (
            json.dumps({"bomFormat": "CycloneDX", "components": [{}] * (COMPONENT_LIMIT + 1)}),
            "at most",
        ),
        ('{"bomFormat": "CycloneDX", "components": ["x"]}', "must be an object"),
        ('{"bomFormat": "CycloneDX", "dependencies": [1]}', "must be an object"),
        ('{"bomFormat": "CycloneDX", "metadata": []}', "metadata and its component"),
        ('{"bomFormat": "CycloneDX", "metadata": {"component": "x"}}', "metadata and its"),
        ('{"bomFormat": "CycloneDX", "metadata": {"tools": "npm"}}', "metadata.tools"),
        ('{"bomFormat": "CycloneDX", "metadata": {"tools": {"components": 1}}}', "tools"),
        (
            '{"bomFormat": "CycloneDX", "dependencies": [{"ref": "a", "dependsOn": "b"}]}',
            "dependsOn",
        ),
        ('{"bomFormat": "CycloneDX", "dependencies": [{"ref": ["a"]}]}', "needs a ref"),
    ]:
        path.write_text(content)
        with pytest.raises(PolicyError, match=message):
            read_bom(path)
    for content in ("[]", '{"bundled": "ui"}', '{"bundled": [1]}', "{"):
        path.write_text(content)
        with pytest.raises(PolicyError):
            read_bundled(path)


def write_inputs(tmp_path: Path, *names: str) -> list[str]:
    """Write a Python export, npm's SBOM, the bundled list, an allow list, and a copyright file.

    Args:
        tmp_path: Per-test directory.
        *names: Python packages to list; they must be installed where the test runs.

    Returns:
        list[str]: The ``build`` command's arguments for these files.

    Raises:
        OSError: If a file cannot be written.
    """
    files = {
        "py.json": python_bom(*names),
        "npm.json": npm_bom(),
        "web.json": {"bundled": ["ui", "lib"]},
        "policy.json": {"shipped": ["MIT"], "tools": [], "declared": {}},
    }
    for name, content in files.items():
        (tmp_path / name).write_text(json.dumps(content))
    (tmp_path / "copyright").write_text("Files: tomlkit*\n")
    return [
        *(
            "build",
            "--python-bom",
            str(tmp_path / "py.json"),
            "--npm-bom",
            str(tmp_path / "npm.json"),
        ),
        *("--npm-bundled", str(tmp_path / "web.json"), "--policy", str(tmp_path / "policy.json")),
        *("--copyright", str(tmp_path / "copyright"), "--name", "app", "--version", "1.2.3"),
        *("--license", "Apache-2.0", "--output", str(tmp_path / "app-sbom.cdx.json")),
    ]


def test_qg_008_build_writes_the_sbom_only_when_every_licence_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """QG-008, SEC-017: tomlkit (MIT, installed) passes; a package not installed stops the build.

    Args:
        tmp_path: Per-test directory.
        monkeypatch: Sets SOURCE_DATE_EPOCH.
        capsys: Captures the report.

    Returns:
        None

    Raises:
        AssertionError: If the SBOM is written despite a problem, or not at all.
    """
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1700000000")
    assert sbom.main(write_inputs(tmp_path, "tomlkit")) == 0
    written = (tmp_path / "app-sbom.cdx.json").read_text()
    assert [c["name"] for c in json.loads(written)["components"]] == ["tomlkit", "ui", "lib"]
    assert "/home/x" not in written
    refused = tmp_path / "refused"
    refused.mkdir()
    assert sbom.main(write_inputs(refused, "tomlkit", "no-such-package-x")) == 1
    assert not (refused / "app-sbom.cdx.json").exists()
    assert "no-such-package-x@1.0: not installed here" in capsys.readouterr().err


def test_qg_008_check_reads_stdin_and_exits_2_on_a_bad_input(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """QG-008: ``check`` passes an allowed package from standard input; a bad allow list exits 2.

    Args:
        tmp_path: Per-test directory.
        monkeypatch: Replaces standard input.
        capsys: Captures the report.

    Returns:
        None

    Raises:
        AssertionError: If the exit status or report is wrong.
    """
    write_inputs(tmp_path, "tomlkit")
    policy = str(tmp_path / "policy.json")

    class Stdin:
        """Standard input whose bytes are the Python export."""

        buffer = (tmp_path / "py.json").open("rb")

    monkeypatch.setattr("sys.stdin", Stdin)
    assert sbom.main(["check", "--python-bom", "-", "--policy", policy]) == 0
    assert "1 Python packages: each licence allowed" in capsys.readouterr().out
    Stdin.buffer.close()
    (tmp_path / "policy.json").write_text("[]")
    assert sbom.main(["check", "--python-bom", str(tmp_path / "py.json"), "--policy", policy]) == 2
    assert "shipped must be a list" in capsys.readouterr().err
