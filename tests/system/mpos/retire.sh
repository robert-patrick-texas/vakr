# MPOS-T11 of tests/system/mpos/run.sh: retire a collector and bring it back (MPOS-012,
# ADR-042, Appendix E.89). Sourced after one_side.sh, whose helpers it takes. Needs
# MPOS_FEATURES naming roles and replication. It waits the 10 minutes after which vakr
# takes a stopped collector as gone.
#
#  1. A device that west alone reads, added on east, the primary.
#  2. vakr refuses to retire west while it reports, and while that device has no other
#     collector. The refusals say what to do.
#  3. With east on for the device and west only pinging it, west is retired: east names no
#     west any more, and the graph of a device keeps west's line.
#  4. Somebody starts west's collector again: it polls nothing, and both nodes warn.
#  5. Restored, west polls again, and the choice for the device is there.
# shellcheck shell=bash
# shellcheck disable=SC2154  # names, window: from run.sh

GONE_SIDE=gone-side

retire_says() {
    # retire_says TEXT: east refuses to retire west, and the refusal holds TEXT.
    local out
    if out=$(on east vakr collector retire west 2>&1); then return 1; fi
    grep -qF "$1" <<<"$out"
}
names_west() { status_of east | cut -f4 | grep -q 'west='; }
names_no_west() {
    local lines
    lines=$(status_of east) && [ -n "$lines" ] && ! cut -f4 <<<"$lines" | grep -q 'west='
}
polls_of_west() {
    # How many polls of its own collector west has stored.
    on west "${PROBE[@]}" rows | awk -F'\t' -v c="$1" '$1 == "obs_poll" && $2 == c {n = $3} END {print n + 0}'
}
west_polled_since() { [ "$(polls_of_west "$1")" -gt "$2" ]; }
warns_of_it() { on "$1" vakr check health 2>&1 | grep -qF "$2"; }
west_only_pings_it() { on east vakr device show "$GONE_SIDE" | grep -q 'collectors_ping_only: west'; }
still_has_wests_line() { ms_between "$(on east "${PROBE[@]}" latency "${names[0]}")" west 45 90; }

mpos_t11() {
    section "MPOS-T11: west is stopped, retired on east, and restored (MPOS-012)"
    if ! { has_feature roles && has_feature replication; }; then
        skip "a collector is retired and restored" "needs MPOS_FEATURES=roles,replication"
        return
    fi
    # shellcheck disable=SC2034  # one_side.sh's helpers look at this device
    local ONE_SIDE=$GONE_SIDE
    local west_c polls
    west_c=$(own_collector west)
    check "an admin adds a device on east" on east vakr device add "$GONE_SIDE" "$ONE_SIDE_IP" \
        --credential "${names[0]}" --interval 30s
    check "the admin turns east off for it" on east vakr device collector east off "$GONE_SIDE"
    check "its page on east shows west's traffic" wait_until 780 traffic_from_west
    check "east refuses to retire west while it reports" retire_says "stop it first"
    check "east refuses to retire its own collector" eval \
        "on east vakr collector retire east 2>&1 | grep -q \"can't retire its own\""
    check "west refuses, and names the primary" eval \
        "on west vakr collector retire west 2>&1 | grep -q '$EAST_INTER'"

    check "west's collector is stopped" on west systemctl stop vakr-collector.service
    hold 600 "the time after which west counts as gone"
    check "east refuses: nobody else polls $GONE_SIDE" wait_until 120 \
        retire_says "vakr device collector east on $GONE_SIDE"
    check "the admin turns east on for it, and west to Ping only" eval \
        "on east vakr device collector east on '$GONE_SIDE' && on east vakr device collector west ping '$GONE_SIDE'"
    check "east named west until now" names_west
    check "west is retired" on east vakr collector retire west
    on east vakr collector list | indent
    check "east names no west in any state" names_no_west
    check "the graph of a device on east keeps west's line" still_has_wests_line
    check "every device is Active on east" wait_until 180 every east active "" "${names[@]}" "$GONE_SIDE"

    check "west's collector starts again" on west systemctl start vakr-collector.service
    check "west hears that it is retired, and warns" wait_until 240 warns_of_it west "so it polls nothing"
    check "east warns that it still reports" wait_until 240 warns_of_it east "still reports"
    hold 60 "the polls that were under way"
    polls=$(polls_of_west "$west_c")
    hold "$window" "what west polls now"
    check "west polled nothing" test "$(polls_of_west "$west_c")" -eq "$polls"
    check "west says so once in its log" eval \
        "[ \"\$(on west journalctl -u vakr-collector --no-pager | grep -c \"collector is retired\")\" = 1 ]"

    check "west is restored" on east vakr collector restore west
    check "west polls again" wait_until 300 west_polled_since "$west_c" "$polls"
    check "east names west again" wait_until 180 names_west
    check "the choice for $GONE_SIDE is there" west_only_pings_it
    check "the admin retires the device" on east vakr device remove "$GONE_SIDE"
}
