#!/usr/bin/env python3
# /// script
# requires-python = ">=3.15"
# dependencies = []
#
# # ty checks a PEP 723 script in its own environment; this lets it resolve
# # the sibling release_* modules, as Python does when running the script.
# [tool.ty.environment]
# extra-paths = ["."]
# ///
# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Build, checksum, sign, verify, tag, and publish a release (blueprint 28.7, ADR-026).

Releases travel from the development host to production sites that trust nothing but the
signed ``SHA256SUMS`` (UPD-001). This tool is the only path to a release: it checks that the
tree is clean, on the release branch, not yet tagged, green in CI, and has no long test due
(QG-016), and that the host has the configured build tools (Node and npm, ADR-035); runs the
configured clean-container build; checksums and SSH-signs the artifacts; verifies that
signature against the signers file the package ships and the last release's; checks that every
asset is there and the package holds what it must (QG-011); and only then tags, pushes, and
creates the GitHub release with notes from the changelog, checked against the configured
layout and followed by generated lines-of-code and versions tables (VER-005..007). Everything
project-specific comes from ``release.toml`` (section 29).

Dependencies:
    release_config, release_checks, release_currency, release_longtests, release_artifacts,
    release_contents, release_publish, release_notes, release_version, release_proc: Sibling
        modules; standard library only.
    External: git, gh (authenticated), ssh-keygen, the build command, cloc
        when ``[notes]`` is configured, and the ``build_tools`` it names.

Safety:
    ``--dry-run`` runs every check and step except tag, push, and release,
    and signs with a throwaway key when the real one is absent. The private
    key is used by path and never read. CI cannot sign: the key lives only
    on the development host.

Example:
    $ uv run tools/release/release.py --dry-run
    $ uv run tools/release/release.py --print-notes
    $ uv run tools/release/release.py --check-contents dist
    $ uv run tools/release/release.py --print-version deb
    7.2.0~rc.1
"""

import argparse
import os
import sys
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path

import release_artifacts as artifacts
import release_checks as checks
import release_contents as contents
import release_currency as currency
import release_notes
from release_config import ConfigError, ReleaseConfig, load_config
from release_longtests import long_tests_done
from release_notes_config import NotesError
from release_proc import CommandError, Runner
from release_publish import changelog_notes, publish, publish_commands
from release_version import VERSION_FORMS, ReleaseVersion, VersionError, read_version_file

DEFAULT_CONFIG = Path(__file__).with_name("release.toml")


def preflight(
    cfg: ReleaseConfig, runner: Runner, version: ReleaseVersion, environ: Mapping[str, str]
) -> list[checks.Outcome]:
    """Run every check that must pass before a real release starts.

    Args:
        cfg: Release configuration.
        runner: Command runner in the repository.
        version: Version being released.
        environ: Process environment.

    Returns:
        list[checks.Outcome]: One outcome per check, in a stable order.

    Raises:
        None
    """
    try:
        sha = checks.head_commit(runner)
        ci = checks.ci_green(runner, cfg.repo, sha, cfg.ci_ignore_checks)
    except CommandError as exc:
        ci = checks.Outcome("CI green for HEAD", False, str(exc))
    notes = changelog_notes(_read(cfg.changelog), version.semver)
    entries = artifacts.signer_entries(cfg.allowed_signers)
    return [
        checks.no_version_override(environ),
        checks.clean_tree(runner),
        checks.on_branch(runner, cfg.branch),
        checks.tag_absent(runner, cfg.remote, version.tag),
        ci,
        checks.Outcome(
            f"{cfg.changelog.name} has a {version.semver} section",
            notes is not None,
            "found" if notes else f"add a '## {version.semver}' section with release notes",
        ),
        checks.Outcome(
            f"{cfg.allowed_signers.name} lists a signer",
            entries > 0,
            f"{entries} signer(s)" if entries else "placeholder only; add the release public key",
        ),
        *([release_notes.layout_outcome(cfg, notes)] if cfg.notes else []),
        *checks.toolchain(runner, cfg.build_tools, cfg.node_version_file),
        *([long_tests_done(runner, cfg.long_tests_check)] if cfg.long_tests_check else []),
        *([currency.updates_current(runner, cfg.update_check)] if cfg.update_check else []),
    ]


def build_sign_verify(
    cfg: ReleaseConfig, runner: Runner, version: ReleaseVersion, *, dry_run: bool, workdir: Path
) -> list[Path]:
    """Build, stage, checksum, sign, and verify; return the files to publish.

    Args:
        cfg: Release configuration.
        runner: Command runner in the repository.
        version: Version being released.
        dry_run: Allow a throwaway key when the real key is absent.
        workdir: Private temporary directory for a throwaway key.

    Returns:
        list[Path]: Staged artifacts, then ``SHA256SUMS`` and its signature.

    Raises:
        CommandError: If the build, signing, or a tool fails.
        artifacts.ArtifactError: If artifacts are missing, the real key is
            absent outside a dry run, verification fails, or the contents
            check fails (QG-011).
        ConfigError: If an artifact pattern is malformed.
    """
    env = {k: v for k, v in runner.env.items() if k != "VERSION_OVERRIDE"}
    print(f"build: {' '.join(cfg.build_command)}", flush=True)
    runner.run(cfg.build_command, capture=False, env=env)
    out_dir = cfg.root / cfg.expand(cfg.output_dir, version)
    staged = artifacts.stage(artifacts.collect(cfg, version), out_dir)
    sums = artifacts.write_sha256sums(staged, out_dir)
    print(f"checksums: {sums} ({len(staged)} artifact(s))")
    key, trusted = cfg.signing_key, artifacts.trusted_signers(cfg, runner, workdir)
    if not key.is_file():
        if not dry_run:
            raise artifacts.ArtifactError(f"signing key not found: {key}")
        key, *trusted = artifacts.throwaway_signer(runner, workdir, cfg.identity, cfg.namespace)
        print(f"sign: {cfg.signing_key} absent; dry run uses a throwaway key")
    signature = artifacts.sign(runner, key, cfg.namespace, sums)
    for signers in trusted:
        ok, detail = artifacts.verify(runner, signers, cfg.identity, cfg.namespace, sums)
        print(f"verify against {signers}: {detail}")
        if not ok:
            raise artifacts.ArtifactError(f"a host would refuse this signature ({signers.name})")
    if not _report(contents.check_contents(cfg, version, out_dir, (sums.name, signature.name))):
        raise artifacts.ArtifactError("the release's contents are incomplete (QG-011)")
    return [*staged, sums, signature]


def release(
    cfg: ReleaseConfig, runner: Runner, *, dry_run: bool, environ: Mapping[str, str]
) -> int:
    """Run a complete release, or a dry run of one.

    Args:
        cfg: Release configuration.
        runner: Command runner in the repository.
        dry_run: Do everything except tag, push, and release.
        environ: Process environment, checked for ``VERSION_OVERRIDE``.

    Returns:
        int: 0 when the release (or a dry run that a real release would
        pass) succeeded, 1 otherwise.

    Raises:
        None
    """
    version = read_version_file(cfg.version_file)
    mode = "dry run" if dry_run else "release"
    print(f"{mode}: {cfg.package} {version.semver} ({version.tag}) to {cfg.repo}")
    outcomes = preflight(cfg, runner, version, environ)
    _report(outcomes)
    blocked = [o for o in outcomes if not o.ok]
    if blocked and not dry_run:
        print(f"release: stopped by {len(blocked)} failed check(s); nothing was built")
        return 1
    try:
        with tempfile.TemporaryDirectory(prefix="release-") as tmp:
            files = build_sign_verify(cfg, runner, version, dry_run=dry_run, workdir=Path(tmp))
            notes = files[-1].with_name("release-notes.txt")
            notes.write_text(release_notes.notes_text(cfg, runner, version, Path(tmp)), "utf-8")
        print(f"notes: {notes}")
        publish(runner, publish_commands(cfg, version, notes, files), dry_run=dry_run)
    except (
        CommandError,
        artifacts.ArtifactError,
        ConfigError,
        VersionError,
        NotesError,
        OSError,
    ) as exc:
        print(f"{mode}: FAILED: {exc}")
        return 1
    if blocked:
        print(f"dry run: complete; a real release would stop at {len(blocked)} failed check(s)")
        return 1
    print(f"{mode}: complete")
    return 0


def _report(outcomes: Sequence[checks.Outcome]) -> bool:
    """Print one line per check outcome.

    Args:
        outcomes: Outcomes in the order to print.

    Returns:
        bool: True when every outcome passed.

    Raises:
        None
    """
    for outcome in outcomes:
        print(f"[{'ok' if outcome.ok else 'FAIL':>4}] {outcome.name}: {outcome.detail}")
    return all(outcome.ok for outcome in outcomes)


def _read(path: Path) -> str:
    """Return a text file's content, or an empty string when it is missing.

    Args:
        path: File to read.

    Returns:
        str: The content, or ``""``.

    Raises:
        None
    """
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def main(argv: Sequence[str] | None = None) -> int:
    """Parse arguments and run a release, a dry run, a version query, or a contents check.

    Args:
        argv: Arguments without the program name; ``None`` means ``sys.argv``.

    Returns:
        int: 0 on success, 1 when a release step fails, 2 on usage or
        configuration errors.

    Raises:
        SystemExit: Raised by argparse for ``--help`` and usage errors.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="repository root")
    parser.add_argument("--dry-run", action="store_true", help="no tag, push, or release")
    parser.add_argument("--print-version", choices=VERSION_FORMS, metavar="FORM")
    parser.add_argument("--version", help="version to print or check instead of VERSION's")
    parser.add_argument(
        "--print-notes", action="store_true", help="print notes from built artifacts"
    )
    parser.add_argument("--check-contents", type=Path, metavar="DIR", help="check a build's assets")
    args = parser.parse_args(argv)
    try:
        if args.print_version:
            source = args.version or (args.root / "VERSION").read_text(encoding="utf-8")
            print(ReleaseVersion.parse(source).render(args.print_version))
            return 0
        cfg = load_config(args.config, args.root.resolve())
        if args.check_contents:
            version = (
                ReleaseVersion.parse(args.version)
                if args.version
                else read_version_file(cfg.version_file)
            )
            return 0 if _report(contents.check_contents(cfg, version, args.check_contents)) else 1
        if args.print_notes:
            with tempfile.TemporaryDirectory(prefix="release-") as tmp:
                version = read_version_file(cfg.version_file)
                print(release_notes.notes_text(cfg, Runner(cfg.root), version, Path(tmp)), end="")
            return 0
        return release(cfg, Runner(cfg.root), dry_run=args.dry_run, environ=os.environ)
    except NotesError as exc:
        print(f"release: {exc}", file=sys.stderr)
        return 1
    except (ConfigError, VersionError, OSError) as exc:
        print(f"release: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
