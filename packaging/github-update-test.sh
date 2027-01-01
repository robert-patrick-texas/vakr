#!/bin/bash
# `make github-update-test`: after a release is published, prove that a host on
# the previous release updates to it from the real GitHub releases (UPD-001..008,
# blueprint 28.7). It needs docker, git, ssh-keygen, and outbound HTTPS.
#
# In a privileged ubuntu:26.04 container booted with systemd it:
#   1. installs FROM from GitHub, checking the release key fingerprint, the
#      SSH signature, and the checksum, as docs/operations/install.md says;
#   2. runs `vakr self-update --yes` to TO and checks the result: version,
#      update record, databases current and vakr-owned, new options listed
#      (or none claimed), recommended packages installed, health not
#      CRITICAL, no telemetry in the pre-update backup;
#   3. rolls back to FROM, and checks the older release accepts the databases
#      (or, when TO's notes carry manual-update-required, refuses its telemetry
#      schema, which is why the release is marked);
#   4. lets vakr-update.service (the timer's unit) update to TO again (for a
#      marked TO: checks the timer skips it, then updates as an operator), then
#      checks a second run changes nothing;
#   5. starts the collector on an empty inventory and stops it cleanly.
#
# Environment:
#   TO    release to update to (default: VERSION)
#   FROM  release to start from (default: the newest published tag before TO)
#   REPO  GitHub repository (default: tools/release/release.toml's repo)
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
# For ICMP_RANGE_OPT and NO_KEYS_OPT, which a systemd node starts with.
# shellcheck source=packaging/container/testlib.sh
. packaging/container/testlib.sh
TO=${TO:-$(cat VERSION)}
REPO=${REPO:-$(sed -n 's/^repo = "\(.*\)"$/\1/p' tools/release/release.toml)}
if [ -z "${FROM:-}" ]; then
    # vakr's own version order, so 1.4.0-rc.1 sorts before 1.4.0 (VER-002).
    FROM=$(git ls-remote --tags --refs "https://github.com/$REPO.git" 'v*' |
        sed 's|.*refs/tags/v||' |
        uv run --quiet python -c '
import sys
from vakr.lifecycle.update.versions import Version
to = Version.parse(sys.argv[1])
older = [Version.parse(t) for t in sys.stdin.read().split() if Version.parse(t) < to]
print(max(older).semver() if older else "")' "$TO")
fi
[ -n "$FROM" ] || { echo "github-update-test: no published release before $TO; set FROM" >&2; exit 2; }
# The trusted key is the one this checkout ships; its fingerprint must match the
# key that signed both releases.
EXPECTED_FP=$(grep -v '^#' packaging/release-signers | awk 'NF {print $3, $4}' |
    ssh-keygen -lf - | awk '{print $2}' | head -1)
echo "github-update-test: $REPO $FROM -> $TO (release key $EXPECTED_FP)"

run=$$
name=vakr-github-update-$run
# This run's own tag: a build elsewhere that moves the shared tag must not take the
# image this run's containers start from (a tag of its own per build, as package-test).
image=vakr-systemd-test:run-$run
cleanup() {
    trap '' INT TERM # a second signal must not cut this short
    docker rm --force "vakr-github-update-${run:?}" >/dev/null 2>&1 || true
    docker image rm "vakr-systemd-test:run-${run:?}" >/dev/null 2>&1 || true
}
trap cleanup EXIT
trap 'trap "" INT TERM; exit 130' INT
trap 'trap "" INT TERM; exit 143' TERM
docker build --quiet --tag vakr-systemd-test --tag "$image" - <packaging/container/Dockerfile.systemd >/dev/null
docker run --detach --name "$name" --privileged --cgroupns=private \
    "${ICMP_RANGE_OPT[@]}" "${NO_KEYS_OPT[@]}" --tmpfs /run --tmpfs /run/lock -v "$PWD/packaging/container:/test:ro" \
    "$image" >/dev/null
for _ in $(seq 60); do
    state=$(docker exec "$name" systemctl is-system-running 2>/dev/null || true)
    case $state in running | degraded) break ;; esac
    sleep 1
done
echo "github-update-test: container systemd state: $state"
# In the background, so a trapped signal ends the wait at once (bash runs a trap only
# after a foreground command returns).
docker exec -e FROM="$FROM" -e TO="$TO" -e REPO="$REPO" -e EXPECTED_FP="$EXPECTED_FP" \
    "$name" bash /test/github-update-inner.sh &
wait "$!"
