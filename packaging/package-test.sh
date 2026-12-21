#!/bin/bash
# `make package-test`: prove the .deb installs, upgrades, and removes cleanly
# (PKG-002..PKG-005, CFGM-005, UPD-003, VER-001). It needs docker, git, and uv.
#
#  1. Static checks of the packaging files (packaging/tests, pytest).
#  2. Build release N from VERSION and a test release N+1 (next patch
#     version, via VERSION_OVERRIDE) into dist/package-test/, side by side.
#     N+1 skips lintian: it differs from N only in its version, and N is
#     linted here (or by `make deb`, when CI passes PACKAGE_TEST_DEB_N).
#     Then, beside steps 3 and 4, release N's assets and the members of its
#     package are checked as a release checks them (QG-011,
#     `tools/release/release.py --check-contents`).
#  3. In a fresh ubuntu:26.04 container: install N, check files, users,
#     directories, config, and commands; remove; reinstall; upgrade to N+1
#     keeping the operator's config; purge (packaging/container/install-test.sh).
#  4. In an ubuntu:26.04 container booted with systemd: the timer, the
#     collector, and the API are shipped disabled; the collector verifies,
#     starts on an empty inventory, reloads, and stops cleanly; the API serves
#     loopback HTTP and its socket (root admin, others refused) beside the
#     collector and stops cleanly, and serves the web UI with its CSP and
#     cache headers; the timer can be enabled;
#     an upgrade restarts vakr.target only if it was running, also after
#     systemd's start limit stopped the services; a refused configuration
#     file leaves them running and is told last; and self-update takes back
#     a release on which the collector does not run
#     (packaging/container/systemd-test.sh). Set
#     PACKAGE_TEST_SYSTEMD=0 where privileged containers are not allowed.
#
# Steps 3 and 4 run side by side once both packages exist; the systemd node
# boots while the packages build. Each job writes its own log under
# dist/package-test/logs/, printed whole when the job ends. Any failed job
# fails the run with its exit status, and every container is removed on
# success, failure, and Ctrl-C.
#
# Environment:
#   PACKAGE_TEST_DEB_N    use this already-built release-N package instead of
#                         building one (CI passes the `make deb` output). Its
#                         folder must hold the build's other assets, the field
#                         kit and the SBOM, as `make deb` leaves them
#   PACKAGE_TEST_SYSTEMD  1 (default) runs step 4; 0 skips it
#   PACKAGE_TEST_REPRO    1 rebuilds release N with no caches, beside the
#                         other jobs, and requires a byte-identical package and SBOM
#                         (PKG-004, QG-010); default 0, CI sets 1
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
# For ICMP_RANGE_OPT, the systemd node's ICMP range.
# shellcheck source=packaging/container/testlib.sh
. packaging/container/testlib.sh
work=dist/package-test
logs=$work/logs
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
install_node=vakr-install-test-$$
systemd_node=vakr-systemd-test-$$
systemd_tag=vakr-systemd-test:run-$$

# Jobs run in the background; each writes $logs/<name>.log.
declare -A job_pid=() job_what=()

start_job() {
    local name=$1 what=$2
    shift 2
    echo "package-test: start: $what"
    "$@" >"$logs/$name.log" 2>&1 &
    job_pid[$name]=$!
    job_what[$name]=$what
}

# await_jobs NAME...: wait for the named jobs and print each log whole as its
# job ends. Returns the exit status of the last job that failed, or 0.
await_jobs() {
    local -A name_of=()
    local name pid status failed=0
    for name in "$@"; do name_of[${job_pid[$name]}]=$name; done
    while [ ${#name_of[@]} -gt 0 ]; do
        status=0
        wait -n -p pid "${!name_of[@]}" || status=$?
        name=${name_of[$pid]}
        unset "name_of[$pid]" "job_pid[$name]"
        echo "package-test: end: ${job_what[$name]} (exit $status); its log:"
        cat "$logs/$name.log"
        if [ "$status" != 0 ]; then
            echo "package-test: FAIL: ${job_what[$name]} (exit $status)"
            failed=$status
        fi
    done
    return "$failed"
}

cleanup() {
    # Remove the test containers first: a docker CLI attached to one ends
    # only when it is gone. Background jobs ignore Ctrl-C, so stop them
    # here; build-deb.sh removes its build container when stopped.
    docker rm --force "$install_node" "$systemd_node" >/dev/null 2>&1 || true
    local pid
    for pid in "${job_pid[@]}"; do kill -TERM "$pid" 2>/dev/null || true; done
    wait || true
    docker image rm "$systemd_tag" >/dev/null 2>&1 || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

run_systemd_test() {
    local state=""
    for _ in $(seq 60); do
        state=$(docker exec "$systemd_node" systemctl is-system-running 2>/dev/null || true)
        case $state in running | degraded) break ;; esac
        sleep 1
    done
    echo "package-test: container systemd state: $state"
    docker exec "${test_env[@]}" "$systemd_node" bash /test/systemd-test.sh
}

rm -rf "$work"
mkdir -p "$work/n" "$work/n1" "$logs"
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

# Both test containers are created here, in the foreground, so cleanup always
# finds them by name.
docker create --rm --name "$install_node" "${mounts[@]}" "${test_env[@]}" ubuntu:26.04 \
    bash /test/install-test.sh >/dev/null
if [ "${PACKAGE_TEST_SYSTEMD:-1}" = 1 ]; then
    docker build --quiet --tag vakr-systemd-test --tag "$systemd_tag" - \
        <packaging/container/Dockerfile.systemd >/dev/null
    # systemd as PID 1 needs a privileged container with its own cgroup
    # tree. It boots while the packages build.
    docker run --detach --name "$systemd_node" --privileged --cgroupns=private \
        "${ICMP_RANGE_OPT[@]}" --tmpfs /run --tmpfs /run/lock "${mounts[@]}" "$systemd_tag" >/dev/null
fi

await_jobs "${builds[@]}"
start_job contents "release N's assets and package members (QG-011)" \
    uv run --quiet tools/release/release.py --check-contents "$assets_n"
start_job install-test "install, remove, reinstall, upgrade, purge in ubuntu:26.04" \
    docker start --attach "$install_node"
if [ "${PACKAGE_TEST_SYSTEMD:-1}" = 1 ]; then
    start_job systemd-test "unit behaviour under a running systemd" run_systemd_test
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
