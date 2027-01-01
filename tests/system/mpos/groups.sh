#!/bin/bash
# `make mpos-test`: the two-position system tests MPOS-T01..T08, T11, T12 (blueprint 27.5,
# ADR-024, Appendix E.91). Opt-in, never part of `make check`. Needs docker with privileged
# containers, uv, curl, and outbound HTTPS (Ubuntu archive, PyPI for snmpsim).
#
# It builds the package (or takes DEB) and runs the groups side by side. Each group is one
# tests/system/mpos/run.sh, with two nodes, a simulator and a log of its own:
#
#   cut     T04, T01, T03, T02: two paths, a partition, and the backfill. The full fleet
#   side    T07, T05: a device that only west reaches; then the primary is lost
#   retire  T11: a collector is retired, and restored
#   add     T12, and T08 between its parts: a collector is added; a check from both
#   update  T06: a pair is updated, one node at a time. Runs when MPOS_OLD_DEB is given
#
# It prints each group's log as the group ends, then one summary. It exits 0 only when every
# group passed, 2 when it can't start. See docs/development/two-position-tests.md.
#
# Environment:
#   DEB                     an already-built package (default: build one)
#   MPOS_SIZE               the group cut's size: release (default: 100 devices each 30 s, a cut
#                           of 330 s or until both nodes warn of the lag), night (100 devices
#                           each 60 s, 600 s) or quick (8 devices each 30 s, 120 s)
#   MPOS_QUICK              1: as MPOS_SIZE=quick
#   MPOS_GROUPS             comma list of the groups to run (default: cut,side,retire,add, or
#                           update alone with MPOS_OLD_DEB)
#   MPOS_PARTITION_SECONDS  MPOS-T01's cut, in place of the size's
#   MPOS_DEVICES            simulated devices of each group, 2 to 100 (default: the size's for
#                           cut, 8 for the others)
#   MPOS_FEATURES           comma list (default roles,replication,promote). none: two nodes
#                           that know nothing of each other, so the group cut alone
#   MPOS_OLD_DEB            the package both nodes start on; DEB is then the update (MPOS-T06)
#   MPOS_UPDATE_FIRST       with MPOS_OLD_DEB: primary (default), peer, or both side by side
#   MPOS_KEEP               1 keeps the containers and the run's image tag, for debugging
set -uo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../../.." || exit 2
# shellcheck source=packaging/container/jobs.sh
. packaging/container/jobs.sh
# shellcheck source=tests/system/mpos/lib.sh
. tests/system/mpos/lib.sh

refuse() { echo "mpos: $*" >&2; exit 2; }

run=$$
dir=dist/mpos-test/$run
export MPOS_RUN=$run MPOS_SIZE=${MPOS_SIZE:-release}
export MPOS_FEATURES=${MPOS_FEATURES:-roles,replication,promote}
[ "${MPOS_QUICK:-0}" = 1 ] && MPOS_SIZE=quick
case $MPOS_SIZE in
    night | release | quick) ;;
    *) refuse "MPOS_SIZE is night, release or quick, not '$MPOS_SIZE'" ;;
esac

paired() { has_feature roles && has_feature replication; }
if [ -n "${MPOS_GROUPS:-}" ]; then IFS=, read -ra asked <<<"$MPOS_GROUPS"
elif [ -n "${MPOS_OLD_DEB:-}" ]; then asked=(update)
elif paired; then asked=(cut side retire add)
else
    asked=(cut)
    skip "the groups side, retire and add" "they need MPOS_FEATURES=roles,replication"
fi
groups=()
for name in "${asked[@]}"; do
    case $name in
        cut | side | retire | add) groups+=("$name") ;;
        update)
            [ -f "${MPOS_OLD_DEB:-}" ] || refuse "the group update needs a package in MPOS_OLD_DEB"
            case ${MPOS_UPDATE_FIRST:-primary} in
                primary | peer) groups+=("update-${MPOS_UPDATE_FIRST:-primary}") ;;
                both) groups+=(update-primary update-peer) ;;
                *) refuse "MPOS_UPDATE_FIRST is primary, peer or both" ;;
            esac ;;
        *) refuse "no group '$name': cut, side, retire, add or update" ;;
    esac
    [ "$name" = cut ] || paired || refuse "the group $name needs MPOS_FEATURES=roles,replication"
done

cleanup() {
    trap '' INT TERM # a second signal must not cut this short
    stop_jobs        # each group removes its own containers and networks
    if [ "${MPOS_KEEP:-0}" = 1 ]; then
        echo "mpos: kept (MPOS_KEEP=1): the containers and networks vakr-mpos-$run-*, the image" \
            "vakr-systemd-test:run-$run, and $dir/work"
        return
    fi
    docker image rm "vakr-systemd-test:run-${run:?}" >/dev/null 2>&1
    rm -rf "dist/mpos-test/${run:?}/work"
}
summary() {
    # summary: one line for each group, how long each of its scenarios took, and what failed.
    # A group passed when its log says so; that its status was 0 is await_jobs' part.
    local name log verdict
    printf '\n== summary of run %s, size %s\n' "$run" "$MPOS_SIZE"
    for name in "${groups[@]}"; do
        log=$dir/$name.log verdict=passed
        grep -qx "mpos-test $name: all checks passed" "$log" || { verdict=FAILED; failed=1; }
        printf '%s: %s in %d s (%d PASS, %d FAIL, %d SKIP); its log: %s\n' "$name" "$verdict" \
            "$(awk '/^TIME/ {s += $2} END {print s + 0}' "$log")" "$(grep -c '^PASS' "$log")" \
            "$(grep -c '^FAIL' "$log")" "$(grep -c '^SKIP' "$log")" "$log"
        grep -E '^(TIME|FAIL|SKIP)' "$log" | indent
    done
}

mkdir -p "$dir/work"
trap cleanup EXIT
trap 'trap "" INT TERM; exit 130' INT
trap 'trap "" INT TERM; exit 143' TERM
echo "mpos: run $run, size $MPOS_SIZE, groups ${groups[*]}"
deb=${DEB:-}
if [ -z "$deb" ]; then
    packaging/build-deb.sh "$dir/work" || exit 2
    deb=$(find "$dir/work" -maxdepth 1 -name 'vakr_*_amd64.deb' | sort | tail -1)
fi
[ -f "$deb" ] || refuse "no package at '$deb'"
cp "$deb" "$dir/work/vakr.deb" || exit 2
if [ -n "${MPOS_OLD_DEB:-}" ]; then cp "$MPOS_OLD_DEB" "$dir/work/old.deb" || exit 2; fi
# This run's own tag: a build elsewhere that moves the shared tag must not take the image
# that this run's containers start from (a tag of its own per build, as package-test).
docker build --quiet --tag vakr-systemd-test --tag "vakr-systemd-test:run-$run" - \
    <packaging/container/Dockerfile.systemd >/dev/null || refuse "the nodes' image is not built"

# shellcheck disable=SC2034  # jobs.sh reads both
JOBS_BY=mpos JOBS_LOGS=$dir
failed=0
for name in "${groups[@]}"; do
    start_job "$name" "group $name" setsid tests/system/mpos/run.sh "$name"
done
await_jobs "${groups[@]}" || failed=1
summary
if [ "$failed" != 0 ]; then echo "mpos-test: FAILED"; exit 1; fi
echo "mpos-test: all checks passed"
