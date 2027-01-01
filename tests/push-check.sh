#!/bin/bash
# The checks before a push, side by side: make targets, each with its own log.
#
#     tests/push-check.sh TARGET...
#
# `make push-check` runs this with its three parts (docs/development/testing.md).
# Each target writes dist/push-check/<target>.log. When one ends, one line gives its
# result and its time; for a failed one the lines that name what failed follow, then the end
# of its log. Every target runs to its end, so no failure hides another. Exits 0 when all
# passed, else 1.
#
# Each target is a process group of its own, so a lost terminal (HUP) tells only this script.
# A stop (INT, TERM, HUP) ends every process of every group, and the script waits until the
# tests have removed their containers.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
logs=dist/push-check
tail_lines=40 reason_lines=20
# How pytest, Vitest, the package tests and make begin a line that names a failure.
reasons='^ *(FAILED|FAIL|ERROR) |\*\*\* \['
mkdir -p "$logs"
declare -A target_of=()

# stop STATUS: end every target that still runs, wait until it cleaned up, and exit.
stop() {
    trap '' INT TERM HUP
    echo "push-check: stopping: ${target_of[*]}" || true # a lost terminal takes no line
    local pid tries=600
    # First make alone. It hands the stop on to the test that it runs, and waits for it: one
    # signal, because a second one would cut a test's clean-up short.
    kill -TERM "${!target_of[@]}" 2>/dev/null || true
    wait || true
    # Then what make does not know, such as a make that a recipe's shell started.
    for pid in "${!target_of[@]}"; do kill -TERM -- "-$pid" 2>/dev/null || true; done
    for pid in "${!target_of[@]}"; do
        while kill -0 -- "-$pid" 2>/dev/null && [ $((tries--)) -gt 0 ]; do sleep 0.1; done
    done
    exit "$1"
}
trap 'stop 130' INT
trap 'stop 143' TERM
trap 'stop 129' HUP

echo "push-check: side by side: $*; logs in $logs/"
set -m # a process group for each job
for target in "$@"; do
    "${MAKE:-make}" --no-print-directory "$target" </dev/null >"$logs/$target.log" 2>&1 &
    target_of[$!]=$target
done

failed=()
while [ ${#target_of[@]} -gt 0 ]; do
    status=0
    wait -n -p pid "${!target_of[@]}" || status=$?
    target=${target_of[$pid]}
    unset "target_of[$pid]"
    if [ "$status" = 0 ]; then
        echo "push-check: passed: $target in $SECONDS s"
        continue
    fi
    failed+=("$target")
    echo "push-check: FAILED: $target in $SECONDS s (exit $status); from $logs/$target.log:"
    grep -E "$reasons" "$logs/$target.log" | head -n "$reason_lines" || true
    echo "..."
    tail -n "$tail_lines" "$logs/$target.log"
done
if [ ${#failed[@]} -gt 0 ]; then
    echo "push-check: FAILED in $SECONDS s: ${failed[*]}"
    exit 1
fi
echo "push-check: all passed in $SECONDS s"
