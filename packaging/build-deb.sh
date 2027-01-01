#!/bin/bash
# Build vakr_<deb version>_amd64.deb in a clean ubuntu:26.04 container
# (PKG-001, PKG-004). `make deb` runs this; it needs docker, git, and uv.
#
# Usage: packaging/build-deb.sh [--no-lintian] [OUTPUT_DIR]  (default: dist)
#   --no-lintian      skip lintian. Only with VERSION_OVERRIDE: package-test
#                     builds its N+1 test release so, because N+1 differs from
#                     release N only in its version and N is linted in the
#                     same run. Every other build runs lintian.
# Environment:
#   VERSION_OVERRIDE  build as this version instead of VERSION. Test builds
#                     only (the upgrade test); tools/release refuses it.
#   BUILDER_IMAGE     the builder image's repository name, without a tag
#                     (default: vakr-deb-builder). Each run also tags the
#                     image <BUILDER_IMAGE>:build-<pid>, runs that tag, and
#                     removes only it, so builds side by side never lose
#                     their image.
#   VAKR_UV_CACHE     docker volume caching uv downloads between builds
#                     (default: vakr-uv-cache; set empty to disable). Every
#                     download is hash-checked, so the cache cannot change output.
#   VAKR_NPM_CACHE    the same for npm downloads of the web UI build
#                     (default: vakr-npm-cache; set empty to disable); npm ci
#                     checks each against web/package-lock.json's integrity hash.
#                     Builds side by side share both volumes safely: uv's cache
#                     takes concurrent readers and writers, and npm's (cacache)
#                     moves each finished file into place and drops any index
#                     line whose hash does not match.
#   VAKR_BUILD_TRACE  set to 1 to trace the in-container build (bash -x)
#
# The source given to the container is every tracked file plus untracked,
# non-ignored files, so work in progress builds too; on a clean tree that is
# exactly the commit. SOURCE_DATE_EPOCH is the commit time, so two builds of
# one commit produce byte-identical packages.
set -euo pipefail

skip_lintian=0
if [ "${1:-}" = --no-lintian ]; then
    skip_lintian=1
    shift
    if [ -z "${VERSION_OVERRIDE:-}" ]; then
        echo "build-deb: --no-lintian is only for test builds; set VERSION_OVERRIDE" >&2
        exit 2
    fi
fi
cd "$(dirname "${BASH_SOURCE[0]}")/.."
out_dir=${1:-dist}
mkdir -p "$out_dir"
out_dir=$(cd "$out_dir" && pwd)
image=${BUILDER_IMAGE:-vakr-deb-builder}
run_tag=$image:build-$$
container=vakr-deb-build-$$
cache=${VAKR_UV_CACHE-vakr-uv-cache}
npm_cache=${VAKR_NPM_CACHE-vakr-npm-cache}

version=${VERSION_OVERRIDE:-$(cat VERSION)}
# One tested mapping from VERSION to the Debian version (VER-002); it also
# rejects anything that is not MAJOR.MINOR.PATCH[-rc.N].
deb_version=$(uv run --quiet tools/release/release.py --print-version deb --version "$version")
test_build=0
if [ -n "${VERSION_OVERRIDE:-}" ]; then
    test_build=1
    echo "build-deb: WARNING: VERSION_OVERRIDE=$version; this is a test build" >&2
fi
epoch=$(git log -1 --format=%ct)

stage=$(mktemp -d)
cleanup() {
    trap '' INT TERM # a second signal must not cut this short
    docker rm --force "$container" >/dev/null 2>&1 || true
    docker image rm "$run_tag" >/dev/null 2>&1 || true
    rm -rf "${stage:?}"
}
trap cleanup EXIT
# Ctrl-C or a stop from package-test removes the build container too.
trap 'trap "" INT TERM; exit 130' INT
trap 'trap "" INT TERM; exit 143' TERM
git ls-files -z --cached --others --exclude-standard |
    while IFS= read -r -d '' path; do
        # Tracked files deleted in the work tree are simply not built.
        if [ -e "$path" ]; then printf '%s\0' "$path"; fi
    done |
    tar --null --files-from=- --create --file="$stage/source.tar"
cp packaging/container/build.sh "$stage/build.sh"

rm -f "${out_dir:?}/vakr_${deb_version:?}_amd64.deb" "${out_dir:?}/vakr-fieldkit.pyz" \
    "${out_dir:?}/vakr-sbom.cdx.json"
docker build --quiet --tag "$image" --tag "$run_tag" - <packaging/Dockerfile >/dev/null

cache_mount=()
if [ -n "$cache" ]; then cache_mount=(--volume "$cache:/root/.cache/uv"); fi
if [ -n "$npm_cache" ]; then cache_mount+=(--volume "$npm_cache:/root/.npm"); fi
# Created in the foreground, so cleanup always finds it by name; started in
# the background, so a trapped signal ends the wait at once (bash runs a trap
# only after a foreground command returns).
docker create --rm --name "$container" \
    --volume "$stage:/in:ro" --volume "$out_dir:/out" "${cache_mount[@]}" \
    --env VAKR_VERSION="$version" --env VAKR_DEB_VERSION="$deb_version" \
    --env VAKR_TEST_BUILD="$test_build" --env VAKR_SKIP_LINTIAN="$skip_lintian" \
    --env SOURCE_DATE_EPOCH="$epoch" --env HOST_UID="$(id -u)" --env HOST_GID="$(id -g)" \
    "$run_tag" bash ${VAKR_BUILD_TRACE:+-x} /in/build.sh >/dev/null
docker start --attach "$container" &
wait "$!"

echo "build-deb: $out_dir/vakr_${deb_version}_amd64.deb and its SBOM, vakr-sbom.cdx.json"
