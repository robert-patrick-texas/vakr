# MPOS-T11 of tests/system/mpos/run.sh: retire a collector and bring it back (MPOS-012,
# ADR-042, Appendix E.89), the group retire. Sourced after one_side.sh, whose helpers it takes.
# soon.py takes the stopped collector as gone after 5 seconds, so nothing here waits vakr's 10
# minutes.
#
#  1. vakr refuses to retire west while it reports, and while a device has no other
#     collector. The refusals say what to do.
#  2. With east on for the device and west only pinging it, west is retired: east names no
#     west any more, and the graph of a device keeps west's line.
#  3. Somebody starts west's collector again: it polls nothing, and both nodes warn.
#  4. Restored, west polls again, and the choice for the device is there.
# shellcheck shell=bash
# shellcheck disable=SC2154  # names, quiet, limit: from run.sh

GONE_SIDE=gone-side
SOON=(/opt/vakr/venv/bin/python /mpos/soon.py)

told() {
    # told NODE TEXT COMMAND...: what the command says there holds TEXT, whatever its exit status.
    # No pipe: run.sh sets pipefail, and a command that refuses or warns ends with an error.
    local out node=$1 text=$2
    shift 2
    out=$(on "$node" "$@" 2>&1)
    grep -qF -- "$text" <<<"$out"
}
retire_says() {
    # retire_says TEXT COMMAND...: east refuses to retire west, and the refusal holds TEXT.
    local out text=$1
    shift
    if out=$(on east "$@" collector retire west 2>&1); then return 1; fi
    grep -qF "$text" <<<"$out"
}
names_west() { status_of east | cut -f4 | grep -q 'west='; }
names_no_west() {
    local lines
    lines=$(status_of east) && [ -n "$lines" ] && ! cut -f4 <<<"$lines" | grep -q 'west='
}
polls_of() {
    # polls_of COLLECTOR: how many polls west has stored of that collector.
    # Nothing when west can't say: no number, so that it never reads as no polls.
    local rows
    rows=$(on west "${PROBE[@]}" rows) || return 1
    awk -F'\t' -v c="$1" '$1 == "obs_poll" && $2 == c {n = $3} END {print n + 0}' <<<"$rows"
}
polled_since() { [ "$(polls_of "$1")" -gt "$2" ]; }
warns_of_it() { told "$1" "$2" vakr check health; }
west_only_pings_it() { told east "collectors_ping_only: west" vakr device show "$GONE_SIDE"; }
has_wests_line() { ms_between "$(on east "${PROBE[@]}" latency "${names[0]}")" west 45 90; }

mpos_t11() {
    section "MPOS-T11: west is stopped, retired on east, and restored (MPOS-012)"
    local west_c polls
    west_c=$(own_collector west)
    check "an admin adds a device on east" on east vakr device add "$GONE_SIDE" "$ONE_SIDE_IP" \
        --credential "${names[0]}" --interval 30s
    check "the admin turns east off for it" on east vakr device collector east off "$GONE_SIDE"
    check "east refuses to retire west while it reports" retire_says "stop it first" vakr
    check "east refuses to retire its own collector" \
        told east "can't retire its own" vakr collector retire east
    check "west refuses, and names the primary" \
        told west "$EAST_INTER" vakr collector retire west

    check "the graph of a device on east has west's line" wait_until "$limit" has_wests_line
    check "west's collector is stopped" on west systemctl stop vakr-collector.service
    check "east refuses: nobody else polls $GONE_SIDE" wait_until 60 \
        retire_says "vakr device collector east on $GONE_SIDE" "${SOON[@]}"
    check "the admin turns east on for it, and west to Ping only" eval \
        "on east vakr device collector east on '$GONE_SIDE' && on east vakr device collector west ping '$GONE_SIDE'"
    check "east named west until now" names_west
    check "west is retired" on east "${SOON[@]}" collector retire west
    on east vakr collector list | indent
    check "east names no west in any state" names_no_west
    check "the graph of a device on east keeps west's line" has_wests_line

    check "west's collector starts again" on west systemctl start vakr-collector.service
    check "west hears that it is retired, and warns" wait_until 180 warns_of_it west "so it polls nothing"
    check "east warns that it still reports" wait_until 120 warns_of_it east "still reports"
    # West's health check says so up to 5 s before its collector reads it. A poll that began by
    # then is stored with the spool's next batch, up to 10 s after its end.
    hold 25 "the polls that were under way"
    polls=$(polls_of "$west_c")
    hold "$quiet" "what west polls now" # must not happen, so a fixed time: two polls
    check "west polled nothing" test "$(polls_of "$west_c")" -eq "$polls"
    check "west says so once in its log" eval \
        "[ \"\$(on west journalctl -u vakr-collector --no-pager | grep -c \"collector is retired\")\" = 1 ]"

    check "west is restored" on east vakr collector restore west
    check "west polls again" wait_until 300 polled_since "$west_c" "$polls"
    check "east names west again" names_west
    check "the choice for $GONE_SIDE is there" west_only_pings_it
}
