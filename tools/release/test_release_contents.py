# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Tests of the release contents check (QG-011, SEC-017).

A release's folder must hold every required artifact, and after signing
``SHA256SUMS`` and its signature; its package must hold a member matching
each ``[contents]`` pattern. The release stops when it does not, and
``--check-contents DIR`` checks a build's folder the same way.

Dependencies:
    pytest; test_release_versions: ``make_deb`` writes a small real package.

Example:
    $ uv run pytest tools/release/test_release_contents.py
"""

import dataclasses
import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import release
import release_versions
from release_config import EXAMPLE, ConfigError, ReleaseConfig, load_config
from release_contents import ContentsConfig, check_contents, parse_contents
from release_version import ReleaseVersion
from test_release import FAKES, write_config
from test_release_versions import make_deb

VERSION = ReleaseVersion.parse("1.2.3")
CONTENTS = {"deb": "dist/{package}_{deb_version}_amd64.deb", "members": ["./usr/bin/x", "./doc/*"]}


def config(root: Path, **overrides: Any) -> ReleaseConfig:
    """Return a configuration with two required artifacts and a [contents] table.

    Args:
        root: Repository root.
        **overrides: Keys that replace the defaults.

    Returns:
        ReleaseConfig: The configuration.

    Raises:
        ConfigError: If an override is invalid.
    """
    artifacts = ["dist/{package}_{deb_version}_amd64.deb", "dist/{package}-sbom.cdx.json"]
    data = EXAMPLE | {"package": "pkg", "artifacts": artifacts, "contents": CONTENTS}
    return ReleaseConfig.from_mapping(data | overrides, root)


def build(folder: Path, members: dict[str, str]) -> None:
    """Write a build's folder: a package with the given members and an SBOM.

    Args:
        folder: The folder.
        members: Member path to content.

    Returns:
        None

    Raises:
        OSError: If a file cannot be written.
    """
    folder.mkdir(parents=True, exist_ok=True)
    make_deb(folder / "pkg_1.2.3_amd64.deb", members)
    (folder / "pkg-sbom.cdx.json").write_text("{}")


@pytest.mark.parametrize(
    ("table", "message"),
    [
        ([], "exactly: deb, members"),
        ({"deb": "x.deb"}, "exactly: deb, members"),
        ({"deb": "x.deb", "members": [], "extra": 1}, "exactly: deb, members"),
        ({"deb": "x.deb", "members": ["x"], "each": [["a/*.sql"]]}, "each must be"),
        ({"deb": "x.deb", "members": ["x"], "each": [["a/*.sql", "./x/sql"]]}, "each must be"),
        ({"deb": "x.deb", "members": ["x"], "each": "a/*.sql"}, "each must be"),
        ({"deb": "", "members": ["x"]}, "deb must be a pattern"),
        ({"deb": "x.deb", "members": "x"}, "deb must be a pattern"),
        ({"deb": "x.deb", "members": []}, "non-empty patterns"),
        ({"deb": "x.deb", "members": ["", "x"]}, "non-empty patterns"),
    ],
)
def test_qg_011_contents_table_is_validated(table: Any, message: str) -> None:
    """QG-011: a malformed [contents] table stops the release before it builds.

    Args:
        table: The table as parsed.
        message: Expected part of the error.

    Returns:
        None

    Raises:
        AssertionError: If a bad table loads.
    """
    with pytest.raises(ConfigError, match=message):
        parse_contents(table)
    with pytest.raises(ConfigError, match=message):
        ReleaseConfig.from_mapping(EXAMPLE | {"contents": table}, Path("/repo"))


def test_qg_011_complete_build_passes(tmp_path: Path) -> None:
    """QG-011: every asset present and every pattern matched passes, one line each.

    Args:
        tmp_path: Per-test directory.

    Returns:
        None

    Raises:
        AssertionError: If a complete build fails.
    """
    build(tmp_path / "out", {"./usr/bin/x": "x", "./doc/LICENSE": "text"})
    outcomes = check_contents(config(tmp_path), VERSION, tmp_path / "out")
    assert [(o.name, o.ok) for o in outcomes] == [
        ("asset pkg_1.2.3_amd64.deb", True),
        ("asset pkg-sbom.cdx.json", True),
        ("pkg_1.2.3_amd64.deb holds every required member", True),
    ]
    assert outcomes[-1].detail == "2 patterns in 2 files"


def test_qg_011_missing_assets_and_members_are_named(tmp_path: Path) -> None:
    """QG-011: a missing SBOM, signature, or member fails with its name.

    Args:
        tmp_path: Per-test directory.

    Returns:
        None

    Raises:
        AssertionError: If a gap passes or is not named.
    """
    out = tmp_path / "out"
    build(out, {"./usr/bin/x": "x"})
    (out / "SHA256SUMS").write_text("")
    (out / "pkg-sbom.cdx.json").rename(out / "other.json")
    also = ("SHA256SUMS", "SHA256SUMS.sig")
    failed = {
        o.name: o.detail for o in check_contents(config(tmp_path), VERSION, out, also) if not o.ok
    }
    assert failed == {
        "asset pkg-sbom.cdx.json": "missing",
        "asset SHA256SUMS.sig": "missing",
        "pkg_1.2.3_amd64.deb holds every required member": "nothing matches ./doc/*",
    }


def test_qg_011_an_unreadable_or_absent_package_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """QG-011: no package, a file that is not one, and too many members each fail.

    Args:
        tmp_path: Per-test directory.
        monkeypatch: Lowers the member bound.

    Returns:
        None

    Raises:
        AssertionError: If the package check passes without reading a package.
    """
    out = tmp_path / "out"
    out.mkdir()
    assert "0 files match" in check_contents(config(tmp_path), VERSION, out)[-1].detail
    (out / "pkg_1.2.3_amd64.deb").write_text("not a package")
    assert "not an ar archive" in check_contents(config(tmp_path), VERSION, out)[-1].detail
    build(out, {"./usr/bin/x": "x", "./doc/a": "a", "./doc/b": "b"})
    monkeypatch.setattr(release_versions, "NAMES_LIMIT", 2)
    assert "more than 2 members" in check_contents(config(tmp_path), VERSION, out)[-1].detail


def test_qg_011_a_link_or_a_dotdot_path_stands_in_for_no_file(tmp_path: Path) -> None:
    """QG-011: a link, or a path that leaves its folder with ``..``, matches no pattern.

    Args:
        tmp_path: Per-test directory.

    Returns:
        None

    Raises:
        AssertionError: If either one passes as the file a pattern needs.
    """
    out = tmp_path / "out"
    build(out, {})
    files = {"./usr/bin/x": "x", "./doc/../etc/x": "x"}
    make_deb(out / "pkg_1.2.3_amd64.deb", files, links={"./doc/a": "/etc/passwd"})
    outcome = check_contents(config(tmp_path), VERSION, out)[-1]
    assert (outcome.ok, outcome.detail) == (False, "nothing matches ./doc/*")


def test_qg_011_check_contents_command_reports_and_exits(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """QG-011: --check-contents prints one line per check and exits 0 or 1.

    Args:
        tmp_path: Per-test directory (the repository root).
        capsys: Captures the report.

    Returns:
        None

    Raises:
        AssertionError: If the exit status or report is wrong.
    """
    settings = EXAMPLE | {"package": "pkg", "artifacts": [CONTENTS["deb"]]}
    toml = tmp_path / "release.toml"
    toml.write_text(
        "".join(f"{key} = {json.dumps(value)}\n" for key, value in settings.items())
        + f'[contents]\ndeb = {json.dumps(CONTENTS["deb"])}\nmembers = ["./a"]\n'
    )
    build(tmp_path / "dist", {"./a": "a"})
    argv = ["--config", str(toml), "--root", str(tmp_path), "--version", "1.2.3"]
    assert release.main([*argv, "--check-contents", str(tmp_path / "dist")]) == 0
    assert "[  ok] pkg_1.2.3_amd64.deb holds every required member" in capsys.readouterr().out
    assert release.main([*argv, "--check-contents", str(tmp_path)]) == 1
    assert "[FAIL] asset pkg_1.2.3_amd64.deb: missing" in capsys.readouterr().out


def test_qg_011_each_file_a_glob_finds_must_be_a_member(tmp_path: Path) -> None:
    """QG-011: a package that lacks a later migration fails, not only one that lacks the first.

    Args:
        tmp_path: Per-test directory, the repository root.

    Returns:
        None

    Raises:
        AssertionError: If a lost file passes, or a glob that finds nothing passes.
    """
    sql = tmp_path / "src/sql"
    sql.mkdir(parents=True)
    for name in ("0001_initial.sql", "0002_more[1].sql"):
        (sql / name).write_text("-- x")
    contents = CONTENTS | {"each": [["src/sql/*.sql", "./lib/*/sql/{name}"]]}
    members = {"./usr/bin/x": "x", "./doc/LICENSE": "t", "./lib/a/sql/0001_initial.sql": "x"}
    build(tmp_path / "out", members)
    outcome = check_contents(config(tmp_path, contents=contents), VERSION, tmp_path / "out")[-1]
    assert (outcome.ok, outcome.detail) == (False, "nothing matches ./lib/*/sql/0002_more[[]1].sql")
    build(tmp_path / "out", members | {"./lib/a/sql/0002_more[1].sql": "x"})
    outcome = check_contents(config(tmp_path, contents=contents), VERSION, tmp_path / "out")[-1]
    assert (outcome.ok, outcome.detail) == (True, "4 patterns in 4 files")
    lost = CONTENTS | {"each": [["src/gone/*.sql", "./lib/{name}"]]}
    outcome = check_contents(config(tmp_path, contents=lost), VERSION, tmp_path / "out")[-1]
    assert (outcome.ok, outcome.detail) == (False, "nothing matches src/gone/*.sql")


def test_qg_011_vakr_release_requires_its_assets_and_package_members() -> None:
    """QG-011, SEC-017: vakr's release.toml requires the field kit and SBOM, and checks the .deb.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If an asset is optional or a required part is not checked.
    """
    here = Path(__file__).resolve().parent
    cfg = load_config(here / "release.toml", here.parents[1])
    assert cfg.artifacts == (
        "dist/{package}_{deb_version}_amd64.deb",
        "dist/{package}-fieldkit.pyz",
        "dist/{package}-sbom.cdx.json",
    )
    assert cfg.contents is not None
    assert cfg.contents.deb == cfg.artifacts[0]
    members = " ".join(cfg.contents.members)
    for part in ("vakr-collector.service", "/share/web/", "templates/config.toml"):
        assert part in members
    globs = sorted(glob for glob, _ in cfg.contents.each)
    assert globs == [f"src/vakr/adapters/sqlite/{db}/sql/*.sql" for db in ("metadata", "telemetry")]
    assert all(any(here.parents[1].glob(glob)) for glob in globs)
    for part in ("doc/vakr/copyright", "doc/LICENSE", "doc/NOTICE", "web-licenses"):
        assert part in members


@pytest.mark.skipif(shutil.which("ssh-keygen") is None, reason="needs ssh-keygen")
def test_qg_011_release_stops_after_signing_when_its_contents_are_incomplete(
    repo: Path,
    run_git: Callable[..., str],
    fake_runner: Any,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """QG-011: a package without a required member stops the release before it publishes.

    Args:
        repo: Throwaway repository on ``main``.
        run_git: Helper that runs git in a repository.
        fake_runner: ``FakeRunner`` class from ``conftest.py``.
        tmp_path: Per-test temporary directory.
        capsys: Captures the tool's report.

    Returns:
        None

    Raises:
        AssertionError: If the release goes on or the gap is not named.
    """
    cfg = load_config(write_config(repo, run_git, tmp_path / "absent_key"), repo)
    cfg = dataclasses.replace(cfg, contents=ContentsConfig(cfg.artifacts[0], ("./usr/bin/x",)))
    fake = fake_runner(repo, FAKES)
    assert release.release(cfg, fake, dry_run=True, environ={}) == 1
    report = capsys.readouterr().out
    assert "[  ok] asset SHA256SUMS.sig: SHA256SUMS.sig" in report
    assert "[FAIL] pkg_1.2.3_amd64.deb holds every required member: cannot read it" in report
    assert "FAILED: the release's contents are incomplete (QG-011)" in report
    assert not [c for c in fake.calls if c[:2] == ["gh", "release"]]
