#!/bin/bash
# The package of the release before the one under test, for a test that updates from it
# (tools/longtests, MPOS-T06). Needs git, curl, ssh-keygen and outbound HTTPS.
#
# Usage: tests/system/previous-release.sh DEB DIR
#   DEB  the package under test; the newest published release before its version is taken
#   DIR  a folder in the repository; the package goes to DIR/from, with its signature and
#        checksum verified
#
# The resilience test updates from the same release, so its prepare_update does the work.
set -euo pipefail

[ $# = 2 ] || { echo "usage: previous-release.sh DEB DIR" >&2; exit 2; }
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
# shellcheck disable=SC2034  # WORK: update.sh reads it, and removes what it holds by that path
WORK=${2#"$(pwd -P)"/}
# shellcheck source=tests/system/resilience/update.sh
. tests/system/resilience/update.sh
prepare_update "$1"
echo "previous-release: $WORK/from/$FROM_DEB"
