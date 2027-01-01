# MPOS-T08 of tests/system/mpos/run.sh: a check from both collectors (vakr device
# check, MPOS-011, ADR-042, Appendix E.85). Sourced after lib.sh and phases.sh.
# Runs only with MPOS_FEATURES naming roles and replication: one node asks the
# other with the replication token.
#
#  1. Ask east, the primary: both answer, each with the time of its own path.
#     Ask west, the peer, which refuses every change but takes a check.
#  2. Ask from west alone: only west answers.
#  3. Cut east from the device, so only west reaches it: west answers, and east says
#     that the device does not.
#  4. Cut the nodes from each other: each node still answers for itself, and says
#     that the other node can't be reached. That is never the device's fault.
#  5. Nothing changed: the device's record has the version that it had.
# shellcheck shell=bash
# shellcheck disable=SC2154  # names, CUT_IPS: from run.sh

NEEDS_BOTH="needs MPOS_FEATURES=roles,replication"

answers_of() {
    # answers_of NODE OPTION...: run vakr device check on NODE, and print each collector's answer as
    # position, ping (ms or the reason), SNMP (ms or the reason), and why the collector gave none.
    local node=$1
    shift
    on "$node" vakr device check "$@" --json 2>/dev/null | answer_lines
}
answer_lines() {
    python3 -c '
import json, sys
half = lambda h: "-" if h is None else h["error"] or str(h["rtt_us"] / 1000)
for op in json.load(sys.stdin)["operations"]:
    for a in op["answer"]:
        print(a["position"], half(a["ping"]), half(a["snmp"]), a["error"] or "-", sep="\t")'
}
answered() {
    # answered ANSWERS POSITION LO HI: that collector's ping took LO to HI ms, and SNMP answered.
    awk -F'\t' -v p="$2" -v lo="$3" -v hi="$4" \
        '$1 == p && $2 ~ /^[0-9.]+$/ && $2 + 0 >= lo && $2 + 0 <= hi && $3 ~ /^[0-9.]+$/ {ok = 1}
        END {exit !ok}' <<<"$1"
}
says() {
    # says ANSWERS POSITION COLUMN TEXT: that column of the collector's line holds the text.
    awk -F'\t' -v p="$2" -v c="$3" -v text="$4" '$1 == p && index($c, text) {ok = 1} END {exit !ok}' \
        <<<"$1"
}
only_from() { [ "$(cut -f1 <<<"$1")" = "$2" ]; }
record_version() { on east vakr device show "$1" --json | grep -o '"version": *[0-9]*'; }

mpos_t08() {
    section "MPOS-T08: a check from both collectors, asked on each node (MPOS-011)"
    if ! { has_feature roles && has_feature replication; }; then
        skip "a check from both collectors" "$NEEDS_BOTH"
        return
    fi
    local device=${names[0]} version found began
    version=$(record_version "$device")
    # West polled nothing for a while, so it may have forgotten the device's hardware address. To ask
    # for it takes one more round trip, 60 ms here. A packet before the check does that.
    on_sh west "echo >/dev/udp/${CUT_IPS[0]}/9"
    sleep 1
    for node in east west; do
        found=$(answers_of "$node" "$device")
        echo "      $device, asked on $node (collector, ping ms, SNMP ms, trouble):"
        indent <<<"$found"
        check "$node: east answers in under 15 ms, with SNMP" answered "$found" east 0 15
        check "$node: west answers in 45 to 90 ms, with SNMP" answered "$found" west 45 90
    done
    found=$(answers_of east "$device" --from west)
    check "--from west asks west alone" only_from "$found" west

    check "east cut from ${#CUT_IPS[@]} devices" nft_drop east mpos_check "${CUT_IPS[@]}"
    for node in east west; do
        found=$(answers_of "$node" "$device")
        indent <<<"$found"
        check "$node: west still answers" answered "$found" west 45 90
        check "$node: east says that the device gives no answer" \
            says "$found" east 2 "no answer to 3 pings"
    done
    check "east's device paths healed" nft_clear east mpos_check

    check "east and west cut from each other" cut_nodes
    for node in east west; do
        local other=west
        [ "$node" = west ] && other=east
        began=$SECONDS
        found=$(answers_of "$node" "$device")
        check "$node: the check ended within a minute" test $((SECONDS - began)) -le 60
        indent <<<"$found"
        check "$node still answers for itself" answered "$found" "$node" 0 90
        check "$node says that the other node can't be reached" says "$found" "$other" 4 "can't be reached"
    done
    check "east-west healed" heal_nodes
    check "the checks changed nothing of the device" test "$(record_version "$device")" = "$version"
}
