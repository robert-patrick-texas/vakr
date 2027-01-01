#!/bin/bash
# `make package-test`: prove the .deb installs, upgrades, and removes cleanly
# (PKG-002..PKG-005, CFGM-005, UPD-003, VER-001). It needs docker, git, and uv.
#
#  1. Static checks of the packaging files (packaging/tests, pytest).
#  2. Build release N from VERSION and a test release N+1 (next patch
#     version, via VERSION_OVERRIDE) into dist/package-test/, side by side.
#     N+1 skips lintian: it differs from N only in its version, and N is
#     linted here (or by `make deb`, when PACKAGE_TEST_DEB_N names its package).
#     Then, beside steps 3 and 4, release N's assets and the members of its
#     package are checked as a release checks them (QG-011,
#     `tools/release/release.py --check-contents`).
#  3. In a fresh ubuntu:26.04 container: install N, check files, users,
#     directories, config, and commands; remove; reinstall; upgrade to N+1
#     keeping the operator's config; purge (packaging/container/install-test.sh).
#  4. In two ubuntu:26.04 containers booted with systemd, each with the package
#     on its own. Set PACKAGE_TEST_SYSTEMD=0 where privileged containers are not
#     allowed.
#     a. packaging/container/systemd-test.sh: the timers, the collector, and
#        the API are shipped disabled; the collector verifies, starts on an
#        empty inventory, reloads, and stops cleanly; the API serves loopback
#        HTTP and its socket (root admin, others refused) beside the collector
#        and stops cleanly, and serves the web UI with its CSP and cache
#        headers; the timers can be enabled, and the inventory timer's unit
#        pulls, applies and reports; self-update to N+1 takes back a release on
#        which the collector does not run; remove and purge stop and unlink the
#        units.
#     b. packaging/container/systemd-upgrade-test.sh: an upgrade restarts
#        vakr.target only if it was running, also after systemd's start limit
#        stopped the services; a refused configuration file, and a migration
#        that fails, leave them running and are told last.
#
# Steps 3, 4a and 4b run side by side once both packages exist; the systemd
# nodes boot while the packages build. Each job writes its own log under
# dist/package-test/logs/, printed whole when the job ends, with the time it
# took (packaging/container/jobs.sh). Any failed job fails the run with its exit
# status, and every container is removed on success, failure, and Ctrl-C.
#
# Environment:
#   PACKAGE_TEST_DEB_N    use this already-built release-N package instead of
#                         building one, such as the one of `make deb`. Its
#                         folder must hold the build's other assets, the field
#                         kit and the SBOM, as `make deb` leaves them
#   PACKAGE_TEST_SYSTEMD  1 (default) runs step 4; 0 skips it
#   PACKAGE_TEST_REPRO    1 rebuilds release N with no caches, beside the
#                         other jobs, and requires a byte-identical package and SBOM
#                         (PKG-004, QG-010); default 0, CI sets 1
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
# For ICMP_RANGE_OPT and NO_KEYS_OPT, which each systemd node starts with.
# shellcheck source=packaging/container/testlib.sh
. packaging/container/testlib.sh
# shellcheck source=packaging/container/jobs.sh
. packaging/container/jobs.sh
work=dist/package-test
# shellcheck disable=SC2034  # both are read in jobs.sh
JOBS_BY=package-test JOBS_LOGS=$work/logs
version_as() { uv run --quiet tools/release/release.py --print-version "$1" --version "$2"; }

version_n=$(cat VERSION)
version_n1=$(version_as next-patch "$version_n")
debver_n=$(version_as deb "$version_n")
debver_n1=$(version_as deb "$version_n1")

echo "package-test: static checks of packaging files"
uv run pytest -p no:cacheprovider -q packaging/tests

deb_n=vakr_${debver_n}_amd64.deb
deb_n1=vakr_${debver_n1}_amd64.deb
test_env=(
    --env DEB_N="/debs/n/$deb_n" --env DEB_N1="/debs/n1/$deb_n1"
    --env DEBVER_N="$debver_n" --env DEBVER_N1="$debver_n1"
    --env PEP_N="$(version_as pep440 "$version_n")" --env PEP_N1="$(version_as pep440 "$version_n1")"
    --env PYTHON_MINOR="$(tr -d '[:space:]' <.python-version)"
)
mounts=(--volume "$PWD/$work:/debs:ro" --volume "$PWD/packaging/container:/test:ro")
run=$$
install_node=vakr-install-test-$run
systemd_node=vakr-systemd-test-$run
upgrade_node=vakr-systemd-upgrade-$run
systemd_tag=vakr-systemd-test:run-$run

cleanup() {
    trap '' INT TERM # a second signal must not cut this short
    # Remove the test containers first: a docker CLI attached to one ends
    # only when it is gone. Background jobs ignore Ctrl-C, so stop them
    # here; build-deb.sh removes its build container when stopped.
    docker rm --force "vakr-install-test-${run:?}" "vakr-systemd-test-${run:?}" \
        "vakr-systemd-upgrade-${run:?}" >/dev/null 2>&1 || true
    stop_jobs
    docker image rm "vakr-systemd-test:run-${run:?}" >/dev/null 2>&1 || true
}
trap cleanup EXIT
trap 'trap "" INT TERM; exit 130' INT
trap 'trap "" INT TERM; exit 143' TERM

boot_node() {
    # boot_node NAME: start a systemd node. systemd as PID 1 needs a privileged
    # container with its own cgroup tree.
    docker run --detach --name "$1" --privileged --cgroupns=private \
        "${ICMP_RANGE_OPT[@]}" "${NO_KEYS_OPT[@]}" --tmpfs /run --tmpfs /run/lock \
        "${mounts[@]}" "$systemd_tag" >/dev/null
}

run_on_node() {
    # run_on_node NAME SCRIPT: wait for the node's systemd, then run SCRIPT inside.
    local state=""
    for _ in $(seq 60); do
        state=$(docker exec "$1" systemctl is-system-running 2>/dev/null || true)
        case $state in running | degraded) break ;; esac
        sleep 1
    done
    echo "package-test: container systemd state: $state"
    docker exec "${test_env[@]}" "$1" bash "/test/$2"
}

rm -rf dist/package-test
mkdir -p "$work/n" "$work/n1" "$JOBS_LOGS"
builds=(build-n1)
assets_n=$work/n
if [ -n "${PACKAGE_TEST_DEB_N:-}" ]; then
    cp "$PACKAGE_TEST_DEB_N" "$work/n/"
    assets_n=$(dirname "$PACKAGE_TEST_DEB_N")
else
    start_job build-n "build release N ($debver_n)" packaging/build-deb.sh "$work/n"
    builds+=(build-n)
fi
start_job build-n1 "build test release N+1 ($debver_n1), without lintian" \
    env VERSION_OVERRIDE="$version_n1" packaging/build-deb.sh --no-lintian "$work/n1"
if [ "${PACKAGE_TEST_REPRO:-0}" = 1 ]; then
    start_job build-repro "rebuild release N with no caches, for reproducibility" \
        env VAKR_UV_CACHE='' VAKR_NPM_CACHE='' packaging/build-deb.sh "$work/repro"
fi

# The test containers are created here, in the foreground, so cleanup always
# finds them by name. The systemd nodes boot while the packages build.
docker create --rm --name "$install_node" "${mounts[@]}" "${test_env[@]}" ubuntu:26.04 \
    bash /test/install-test.sh >/dev/null
if [ "${PACKAGE_TEST_SYSTEMD:-1}" = 1 ]; then
    docker build --quiet --tag vakr-systemd-test --tag "$systemd_tag" - \
        <packaging/container/Dockerfile.systemd >/dev/null
    boot_node "$systemd_node"
    boot_node "$upgrade_node"
fi

await_jobs "${builds[@]}"
start_job contents "release N's assets and package members (QG-011)" \
    uv run --quiet tools/release/release.py --check-contents "$assets_n"
start_job install-test "install, remove, reinstall, upgrade, purge in ubuntu:26.04" \
    docker start --attach "$install_node"
if [ "${PACKAGE_TEST_SYSTEMD:-1}" = 1 ]; then
    start_job systemd-test "units, API, web UI, timers and self-update under a running systemd" \
        run_on_node "$systemd_node" systemd-test.sh
    start_job systemd-upgrade-test "upgrades and refused files under a running systemd" \
        run_on_node "$upgrade_node" systemd-upgrade-test.sh
fi
await_jobs "${!job_pid[@]}"

if [ "${PACKAGE_TEST_REPRO:-0}" = 1 ]; then
    if ! cmp "$work/n/$deb_n" "$work/repro/$deb_n"; then
        echo "package-test: FAIL: two builds of one commit differ (PKG-004)"
        exit 1
    fi
    if ! cmp "$assets_n/vakr-sbom.cdx.json" "$work/repro/vakr-sbom.cdx.json"; then
        echo "package-test: FAIL: two builds of one commit write different SBOMs (SEC-017)"
        exit 1
    fi
    echo "package-test: PASS: rebuild and its SBOM are byte-identical ($(sha256sum <"$work/n/$deb_n" | cut -c1-16)...)"
fi
echo "package-test: passed"
