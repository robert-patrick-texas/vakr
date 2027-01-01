#!/bin/bash
# `make resilience-test`: the resilience system tests of MVP-ACC-06 (blueprint
# 27.6, Appendix E.36 and E.92). Opt-in, never part of `make check`. Needs docker
# with privileged containers, uv, curl, git, ssh-keygen, setsid, and outbound
# HTTPS (Ubuntu archive, PyPI, and GitHub for S0).
#
# It runs two groups of scenarios side by side. Each has a node, a simulated
# fleet, a network and a folder of its own, and its own accounting:
#   stops   S0 a self-update while collecting, S1 a restart, S2 a host reboot
#   faults  S3 the telemetry store unavailable, S4 an abrupt power loss
# group.sh runs one group and says what it does. This script builds the package
# (or takes DEB), starts the groups, prints the log of each when it ends, and
# exits 1 unless both passed. Every name carries this run's ID, so two runs can
# go on one host. Stopped with TERM or INT, it removes what it made.
#
# Environment:
#   DEB                an already-built package (default: build one)
#   RESIL_DEVICES      simulated devices of each group, 2 to 50 (default 8)
#   RESIL_OUTAGE       seconds the telemetry store stays unavailable (default 180)
#   RESIL_SCENARIOS    comma list of update, restart, reboot, storage, power
#                      (default all); a group with none of them does not run, and a
#                      name with a mistake stops the run
#   RESIL_FROM         the release S0 updates from (default: the newest published
#                      release before the package)
#   RESIL_KEEP         1 keeps the containers and the run's image tag, for debugging
#   RESIL_NET_BASE     the first two octets of the networks (default 172.29.); each
#                      group takes the first free /24 from .86 to .95
# See docs/development/resilience-tests.md.
set -uo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../../.." || exit 2
RUN=$$
# shellcheck source=packaging/container/jobs.sh
. packaging/container/jobs.sh
# shellcheck source=tests/system/resilience/lib.sh
. tests/system/resilience/lib.sh
work=dist/resilience-test/run-$RUN
# shellcheck disable=SC2034  # both are read in jobs.sh
JOBS_BY=resilience JOBS_LOGS=$work
image=vakr-systemd-test:run-$RUN

scenarios=${RESIL_SCENARIOS:-update,restart,reboot,storage,power}
scenarios=${scenarios//[[:space:]]/} # "update, storage" names two
known_scenarios "$scenarios" || exit 2

cleanup() {
    trap '' INT TERM
    stop_jobs
    rm -rf "dist/resilience-test/run-${RUN:?}/package"
    if [ "${RESIL_KEEP:-0}" = 1 ]; then
        echo "resilience: image $image kept (RESIL_KEEP=1)"
    else
        docker image rm "vakr-systemd-test:run-${RUN:?}" >/dev/null 2>&1 || true
    fi
}
trap cleanup EXIT
trap 'trap "" INT TERM; echo "resilience: stopped; removing what the run made"; exit 130' INT
trap 'trap "" INT TERM; echo "resilience: stopped; removing what the run made"; exit 143' TERM

# Process IDs come round again, and an old run log would read as silent loss.
rm -rf "dist/resilience-test/run-${RUN:?}"
mkdir -p "$work"
deb=${DEB:-}
if [ -z "$deb" ]; then
    packaging/build-deb.sh "$work/package" || exit 2
    deb=$(find "$work/package" -maxdepth 1 -name 'vakr_*_amd64.deb')
fi
[ -f "$deb" ] || { echo "resilience: no package at '${deb}'"; exit 2; }
# This run's own tag: a build elsewhere that moves the shared tag must not take the
# image this run's containers start from (a tag of its own per build, as package-test).
docker build --quiet --tag vakr-systemd-test --tag "$image" - \
    <packaging/container/Dockerfile.systemd >/dev/null || exit 2

groups=()
for group in stops faults; do
    names=$(scenarios_of "$group" "$scenarios")
    [ -n "$names" ] || continue
    groups+=("$group")
    start_job "$group" "$group ($names)" \
        setsid tests/system/resilience/group.sh "$RUN" "$group" "$names" "$deb"
done
[ ${#groups[@]} -gt 0 ] || { echo "resilience: no group ran, so nothing was tested"; exit 2; }
await_jobs "${groups[@]}"
failed=$?

printf '\n== summary\n'
for group in "${groups[@]}"; do echo "$group: ${job_end[$group]}"; done
if [ "$failed" != 0 ]; then
    echo "resilience-test: FAILED; the logs are in $work"
    exit 1
fi
echo "resilience-test: all checks passed"
