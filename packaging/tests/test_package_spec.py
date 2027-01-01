# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: S101 - pytest assertions (the repo's tests/** ignore does not reach here)
"""Static checks of the package spec, maintainer scripts, and build inputs (PKG-001..PKG-005).

The container tests (``make package-test``) prove the built package works;
these fast checks pin the decisions behind it so a careless edit fails in
seconds: the files nfpm may place outside ``/opt/vakr``, the absence of
conffiles (CFGM-005), strict maintainer scripts that never overwrite
operator config or delete telemetry history, lintian overrides that are
justified and confined to the bundled runtime, the release signer identity
(ADR-026), and pinned build inputs.

Dependencies:
    pytest: Test runner.
    subprocess: ``sh -n`` syntax checks of the maintainer scripts.
    vakr.service.units: The units that self-update and the health check watch.

Safety:
    Read-only; nothing is built or installed.

Example:
    $ uv run pytest packaging/tests
"""

import re
import subprocess
from pathlib import Path

import pytest

from vakr.cli.selfupdate_extras import NEEDRESTART
from vakr.service.units import UNITS

PKG = Path(__file__).resolve().parents[1]
REPO = PKG.parent
OVERRIDABLE = {
    # Owner decision (ADR-025) and bundled-interpreter tags (PKG-004).
    "dir-or-file-in-opt",
    "embedded-library",
    "hardening-no-pie",
    "package-installs-python-pycache-dir",
    "python3-script-but-no-python3-dep",
    "unstripped-binary-or-object",
    "unusual-interpreter",
    "wrong-path-for-interpreter",
}

UNIT_OVERRIDES = {
    # Owner approval 2026-10-20: vakr's services join the package's own
    # vakr.target (6.2), which lintian calls unusual. Units must live in
    # /usr/lib/systemd/system, so this is the one override outside /opt/vakr.
    "systemd-service-file-refers-to-unusual-wantedby-target": "[usr/lib/systemd/system/vakr-",
}


def nfpm_entries() -> list[dict[str, str]]:
    """Extract the ``contents`` entries of ``nfpm.yaml`` without a YAML library.

    Args:
        None

    Returns:
        list[dict[str, str]]: ``src``, ``dst``, and optional ``type`` per entry.

    Raises:
        OSError: If the spec cannot be read.
    """
    entries: list[dict[str, str]] = []
    for line in (PKG / "nfpm.yaml").read_text(encoding="utf-8").splitlines():
        match = re.match(r"\s*(-\s+)?(src|dst|type|packager):\s*(\S+)", line)
        if match and match.group(2) == "src" and match.group(1):
            entries.append({})
        if match and entries:
            entries[-1][match.group(2)] = match.group(3)
    return entries


def test_nfpm_places_only_integration_points_outside_opt() -> None:
    """PKG-002, CFGM-005: everything under /opt/vakr; no conffiles at all.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If an unexpected destination or a config type appears.
    """
    entries = nfpm_entries()
    outside = sorted(e["dst"] for e in entries if not e["dst"].startswith("/opt/vakr"))
    assert outside == [
        "/usr/bin/vakr",
        "/usr/lib/systemd/system/vakr-api.service",
        "/usr/lib/systemd/system/vakr-collector.service",
        "/usr/lib/systemd/system/vakr-inventory.service",
        "/usr/lib/systemd/system/vakr-inventory.timer",
        "/usr/lib/systemd/system/vakr-update.service",
        "/usr/lib/systemd/system/vakr-update.timer",
        "/usr/lib/systemd/system/vakr.target",
        "/usr/lib/sysusers.d/vakr.conf",
        "/usr/lib/tmpfiles.d/vakr.conf",
        "/usr/share/doc/vakr/changelog.gz",
        "/usr/share/doc/vakr/copyright",
        "/usr/share/lintian/overrides/vakr",
    ]
    assert not [e for e in entries if e.get("type", "").startswith("config")]
    for entry in entries:
        if entry["src"].startswith("packaging/"):
            assert (REPO / entry["src"]).is_file(), entry["src"]


def test_nfpm_version_and_dependencies() -> None:
    """PKG-001, VER-001: version from the build, verbatim; required dependencies.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If the version source or a dependency changes.
    """
    spec = (PKG / "nfpm.yaml").read_text(encoding="utf-8")
    assert "version: ${VAKR_DEB_VERSION}\n" in spec
    assert "version_schema: none\n" in spec
    for dep in ("ca-certificates", "openssh-client", "openssl", "systemd", "tzdata", "libc6 (>= "):
        assert f"      - {dep}" in spec
    assert "      - snmp\n" in spec


@pytest.mark.parametrize("script", ["postinst", "prerm", "postrm"])
def test_maintainer_scripts_are_strict_posix_sh(script: str) -> None:
    """Debian policy: maintainer scripts use ``set -e`` and parse with ``sh -n``.

    Args:
        script: Maintainer script name.

    Returns:
        None

    Raises:
        AssertionError: If the script is not strict or does not parse.
    """
    path = PKG / "scripts/deb" / script
    text = path.read_text(encoding="utf-8")
    assert text.startswith("#!/bin/sh\n")
    assert "\nset -e\n" in text
    assert path.stat().st_mode & 0o111, "maintainer script must be executable"
    subprocess.run(["sh", "-n", str(path)], check=True)  # noqa: S603, S607


def test_postinst_never_overwrites_operator_config() -> None:
    """CFGM-005, PKG-003: config.toml is created only when absent; upgrades restart what ran.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If the guard or restart behaviour is missing.
    """
    postinst = (PKG / "scripts/deb/postinst").read_text(encoding="utf-8")
    assert '[ -e "$CONFIG" ] && return 0' in postinst
    assert "systemctl restart $again" in postinst
    # A restart of the target would start a service that a person stopped (E.50).
    assert "try-restart vakr.target" not in postinst
    assert "systemd-sysusers vakr.conf" in postinst
    assert "systemd-tmpfiles --create vakr.conf" in postinst


def test_updates_clear_the_start_limit_of_every_unit_they_restart() -> None:
    """SVC-009, E.14 decision 7: the package and self-update name the units of vakr.target.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If a unit joins the target and either does not know it.
    """
    members = {
        path.name
        for path in (PKG / "systemd").glob("*.service")
        if "\nPartOf=vakr.target\n" in path.read_text(encoding="utf-8")
    }
    postinst = (PKG / "scripts/deb/postinst").read_text(encoding="utf-8")
    (named,) = re.findall(r'^SERVICES="([^"]*)"$', postinst, re.MULTILINE)
    assert members == set(UNITS) == set(named.split())
    assert "systemctl reset-failed $SERVICES" in postinst


def test_nothing_restarts_or_migrates_before_the_start_check() -> None:
    """E.14 decision 8, CFGM-T15: the script's order, and the file that holds needrestart back.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If a step moved before the check.
    """
    postinst = (PKG / "scripts/deb/postinst").read_text(encoding="utf-8")
    steps = 'for step in "config upgrade --dry-run" "config validate" "config upgrade"; do'
    assert steps in postinst
    main = postinst[postinst.index("    configure)") :]
    order = ["mark_unfinished", "if upgrade_config && migrate_databases; then",
             'restart_if_active "$2"', 'rm -f "$UNFINISHED" "$NEEDRESTART"', "report_unfinished",
             ]  # fmt: skip
    assert [main.index(step) for step in order] == sorted(main.index(step) for step in order)
    postrm = (PKG / "scripts/deb/postrm").read_text(encoding="utf-8")
    marks = ("/var/lib/vakr-update/unfinished", f"/{NEEDRESTART}")
    assert all(f"={mark}\n" in postinst and mark in postrm for mark in marks)


def test_postrm_purge_keeps_telemetry_history() -> None:
    """PKG-005: purge removes /etc/vakr but never /var/lib/vakr.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If purge would delete history or skip the notice.
    """
    postrm = (PKG / "scripts/deb/postrm").read_text(encoding="utf-8")
    assert "rm -rf /etc/vakr /var/cache/vakr" in postrm
    assert "rm -rf /var/lib/vakr" not in postrm
    assert "kept telemetry history in /var/lib/vakr" in postrm
    assert "sudo rm -r /var/lib/vakr" in postrm  # the notice names no deferred command (E.55 #23)
    assert "vakr data purge" not in postrm


def test_lintian_overrides_are_justified_and_confined() -> None:
    """PKG-004: only allowed tags, each with a written reason, all under /opt/vakr.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If an override is unjustified or too broad.
    """
    lines = (PKG / "lintian/vakr").read_text(encoding="utf-8").splitlines()
    overrides = [(n, line) for n, line in enumerate(lines) if line.startswith("vakr: ")]
    assert overrides
    for n, line in overrides:
        tag = line.split()[1]
        assert tag in OVERRIDABLE or tag in UNIT_OVERRIDES, (
            f"override for {tag} needs owner approval"
        )
        assert line.rstrip().endswith("]"), f"override without a pointer: {line}"
        confined = UNIT_OVERRIDES.get(tag, "[opt/vakr/")
        assert confined in line, f"override outside {confined.strip('[')}: {line}"
        preceding = lines[n - 1]
        assert preceding.startswith("#") or preceding.startswith("vakr: "), "no justification"


def test_only_a_test_build_may_skip_lintian(tmp_path: Path) -> None:
    """PKG-004: ``build-deb.sh --no-lintian`` refuses a build of the real version.

    package-test skips lintian only on its N+1 test build, which sets
    ``VERSION_OVERRIDE``. Without it the script stops before building anything,
    so a release build cannot lose lintian by accident.

    Args:
        tmp_path: An output directory that must stay empty.

    Returns:
        None

    Raises:
        AssertionError: If the script accepts the flag or builds anything.
    """
    env = {"PATH": "/usr/bin:/bin"}
    run = subprocess.run(  # noqa: S603
        [str(PKG / "build-deb.sh"), "--no-lintian", str(tmp_path / "out")],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 2
    assert "only for test builds" in run.stderr
    assert not (tmp_path / "out").exists()
    build = (PKG / "container/build.sh").read_text(encoding="utf-8")
    assert '[ "${VAKR_TEST_BUILD:-0}" = 1 ] || die "only a test build may skip lintian"' in build


def test_release_signers_entries_use_the_release_identity() -> None:
    """ADR-026: any listed key uses principal and namespace ``vakr-release``.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If a key line uses another identity or namespace.
    """
    for line in (PKG / "release-signers").read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            assert line.startswith('vakr-release namespaces="vakr-release" ssh-'), line


def test_build_inputs_are_pinned() -> None:
    """PKG-004: uv, nfpm, Go, Node, and the build backend are pinned and verified.

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If an unpinned input appears.
    """
    dockerfile = (PKG / "Dockerfile").read_text(encoding="utf-8")
    assert re.search(r"FROM ghcr.io/astral-sh/uv:0\.14\.0@sha256:[0-9a-f]{64} ", dockerfile)
    assert re.search(r"FROM golang:1\.27\.5@sha256:[0-9a-f]{64} ", dockerfile)
    node = re.search(r"FROM node:(\d+\.\d+\.\d+)-trixie-slim@sha256:[0-9a-f]{64} ", dockerfile)
    assert node is not None
    # ADR-035 #16: the builder, CI, and the release host run the release web/.node-version pins.
    pinned = (PKG.parent / "web/.node-version").read_text(encoding="utf-8").strip()
    assert node.group(1) == pinned
    # The browser tests' image takes the same uv and Node images (WEB-T01 to WEB-T11).
    e2e = (PKG.parent / "tests/e2e/container/Containerfile").read_text(encoding="utf-8")
    for image in ("ghcr.io/astral-sh/uv:", "node:"):
        line = re.compile(rf"^FROM {re.escape(image)}\S+", re.MULTILINE)
        assert line.findall(e2e) == line.findall(dockerfile), image
    assert "nfpm/v2/cmd/nfpm@v2.49.2" in dockerfile
    requirements = [
        line
        for line in (PKG / "build-constraints.txt").read_text(encoding="utf-8").splitlines()
        if line and not line.startswith(("#", " "))
    ]
    assert requirements
    assert all(re.fullmatch(r"[a-z0-9-]+==\S+ \\", line) for line in requirements)
    # TOOLS-004: a held package's constraint in pyproject.toml must not reach the
    # hash-checked install of uv.lock's export, which accepts exact pins only.
    build = (PKG / "container/build.sh").read_text(encoding="utf-8")
    assert re.search(r"uv pip install --no-config [^\n]*--require-hashes", build)


def test_systemd_test_nodes_set_the_icmp_range() -> None:
    """Every systemd test node starts with the shared ICMP range option (ICMP-012).

    Docker leaves ``net.ipv4.ping_group_range`` at the kernel default when it
    runs in a user namespace, and the collector's startup check then fails in
    the node, so each script that boots one passes ``ICMP_RANGE_OPT``.
    ``NO_KEYS_OPT`` keeps the nodes from using up the kernel's keys, after which no
    container of the host starts (E.91 #7).

    Args:
        None

    Returns:
        None

    Raises:
        AssertionError: If a node's ``docker run`` lacks an option, or a script
            that boots a node is not one of the five known ones.
    """
    testlib = (PKG / "container" / "testlib.sh").read_text(encoding="utf-8")
    assert 'ICMP_RANGE_OPT=(--sysctl "net.ipv4.ping_group_range=0 65535")' in testlib
    profile = "packaging/container/no-kernel-keys.json"
    assert f'NO_KEYS_OPT=(--security-opt "seccomp=$PWD/{profile}")' in testlib
    assert (REPO / profile).is_file()
    booting = set()
    for script in sorted([*PKG.rglob("*.sh"), *(REPO / "tests" / "system").rglob("*.sh")]):
        text = script.read_text(encoding="utf-8").replace("\\\n", " ")
        nodes = [
            ln for ln in text.splitlines() if "docker run" in ln and "--cgroupns=private" in ln
        ]
        if not nodes:
            continue
        booting.add(script.relative_to(REPO).as_posix())
        assert ". packaging/container/testlib.sh" in text, script.name
        for node in nodes:
            assert '"${ICMP_RANGE_OPT[@]}" "${NO_KEYS_OPT[@]}"' in node, script.name
    assert booting == {
        "packaging/package-test.sh",
        "packaging/github-update-test.sh",
        "tests/system/hirdir/run.sh",
        "tests/system/mpos/run.sh",
        "tests/system/resilience/group.sh",
    }
