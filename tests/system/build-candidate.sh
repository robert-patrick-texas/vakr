#!/bin/bash
# The package under test for the long tests (tools/longtests, Appendix E.93). Needs docker,
# git, uv, and outbound HTTPS.
#
# Usage: tests/system/build-candidate.sh DIR
#   DIR  the package goes there, with the build's other assets
#
# Until the release commit, VERSION names the last release. A package of that version
# would be updated from the release before it, and no long test would run the update that
# users make. So once the release of VERSION is out, the package gets the next patch
# version, as in packaging/package-test.sh: then the tests start from the newest release,
# and the release commit, which changes only VERSION, starts from the same one. On the
# commit of a release itself the version stays.
set -euo pipefail

[ $# = 1 ] || { echo "usage: build-candidate.sh DIR" >&2; exit 2; }
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
WORK=$1 # update.sh reads it
# shellcheck source=tests/system/resilience/update.sh
. tests/system/resilience/update.sh

version=$(cat VERSION)
next=$(uv run --quiet tools/release/release.py --print-version next-patch --version "$version")
repo=$(sed -n 's/^repo = "\(.*\)"$/\1/p' tools/release/release.toml)
# The same question as the tests ask, so the release that they start from is never another one.
newest=$(previous_release "$repo" "$next")
released=$(git rev-parse --quiet --verify "refs/tags/v$version^{commit}" || true)
if [ "$newest" = "$version" ] && [ "$released" != "$(git rev-parse HEAD)" ]; then
    echo "build-candidate: $version is released, so the package under test is $next"
    export VERSION_OVERRIDE=$next
fi
packaging/build-deb.sh "$WORK"
