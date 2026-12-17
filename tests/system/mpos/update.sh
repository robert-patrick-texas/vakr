# MPOS-T06 of tests/system/mpos/run.sh: updating a pair, one node at a time (E.13
# decision 6, E.42 decision 15). Sourced after lib.sh and promote.sh. Runs instead of
# the other phases, only when MPOS_OLD_DEB names the package that both nodes start on.
#
#  1. On the old release, mark an interface High priority on east, and give a second one a
#     download rate alone; west copies both.
#  2. Update one node (MPOS_UPDATE_FIRST: primary or peer). Its migration fills the blank
#     upload rate (metadata migration 0014). Copying stops, and west says why; both nodes go
#     on showing every device Active, and the other node keeps its copy.
#  3. Update the other node. The copies agree again: High priority, and both rates, on both.
# shellcheck shell=bash
# shellcheck disable=SC2154  # names, window: from run.sh

version_on() { on "$1" dpkg-query -W -f='${Version}' vakr; }
update_node() {
    # update_node NODE: install the package under test over the old one, as apt does.
    on_sh "$1" "export DEBIAN_FRONTEND=noninteractive; cp /work/vakr.deb /tmp/new.deb && \
        chmod 0644 /tmp/new.deb && apt-get -qq install -y /tmp/new.deb >/tmp/apt-update.log 2>&1" &&
        [ "$(version_on "$1")" != "$old_version" ] &&
        on "$1" systemctl is-active --quiet vakr-collector.service vakr-api.service
}
port_of() { on east "${PROBE[@]}" port "$1"; }
rates_of() { on "$1" "${PROBE[@]}" rates "$2" "$3"; }
discovered() {
    # discovered DEVICE...: east knows at least one interface of each; the probe prints None for none.
    local name port
    for name in "$@"; do
        port=$(port_of "$name") && [ -n "$port" ] && [ "$port" != None ] || return 1
    done
}
tiers_of() { on "$1" "${PROBE[@]}" tiers; }
has_tier() { tiers_of "$1" | awk -F'\t' -v t="$2" -v n="$3" '$1 == t && $2 == n {ok = 1} END {exit !ok}'; }
pull_says_why() {
    # The peer's record of its metadata pull names both schemas and the way out.
    on west cat /var/lib/vakr/replication/metadata-pull.json | grep -q "run the same vakr release on both"
}
polls_on() {
    # polls_on NODE: the node's own collector stores new polls.
    local before
    before=$(poll_rows "$1") && wait_until 180 grew "$1" "$before"
}

mpos_t06() {
    local first=east second=west device=${names[0]} port port2 old_high=high
    local lone=$'100000000\tNone' filled=$'100000000\t100000000'
    [ "${MPOS_UPDATE_FIRST:-primary}" = peer ] && first=west second=east
    section "MPOS-T06: update ${MPOS_UPDATE_FIRST:-primary} first; the peer never reads another schema"
    old_version=$(version_on east)
    # Until 0.9.0, High priority was stored as primary (configuration migration 3 to 4).
    dpkg --compare-versions "$old_version" lt 0.9.0 && old_high=primary
    # A device is Active before its interfaces are discovered.
    check "old release: east discovered two devices" wait_until 300 discovered "${names[0]}" "${names[1]}"
    port=$(port_of "$device")
    check "old release: $device $port is marked High priority on east" \
        on east vakr interface annotate "$device" "$port" --high-priority
    port2=$(port_of "${names[1]}")
    check "old release: ${names[1]} $port2 gets a download rate alone on east" \
        on east vakr interface annotate "${names[1]}" "$port2" --down-mbps 100
    check "old release: west copies both" wait_until 180 converged
    check "old release: the mark is stored as $old_high" has_tier west "$old_high" 1
    check "old release: the upload rate stays blank" \
        equals "$(rates_of west "${names[1]}" "$port2")" "$lone"

    check "$first updates from $old_version" update_node "$first"
    check "west says why it copies nothing" wait_until 180 pull_says_why
    check "$first stores the mark as high" has_tier "$first" high 1
    check "$second keeps it as $old_high" has_tier "$second" "$old_high" 1
    check "$first fills the upload rate (metadata migration 0014)" \
        equals "$(rates_of "$first" "${names[1]}" "$port2")" "$filled"
    check "$second keeps it blank" equals "$(rates_of "$second" "${names[1]}" "$port2")" "$lone"
    if [ "$first" = east ]; then
        # A value that the old release does not know, and Primary in its new meaning.
        check "east marks a second interface Primary" on east vakr interface annotate \
            "${names[1]}" "$(port_of "${names[1]}")" --interest primary
        hold 75 "one metadata pull of the old peer"
        check "west still holds the copy from before" has_tier west "$old_high" 1
        check "and its blank upload rate" equals "$(rates_of west "${names[1]}" "$port2")" "$lone"
    fi
    for node in east west; do
        check "$node goes on polling" polls_on "$node"
        check "$node shows all $DEVICE_COUNT devices Active" wait_until 180 all_active "$node"
    done

    check "$second updates from $old_version" update_node "$second"
    check "the two copies agree again" wait_until 300 converged
    check "the mark is High priority on east" has_tier east high 1
    check "the mark is High priority on west" has_tier west high 1
    for node in east west; do
        check "$node has both rates" equals "$(rates_of "$node" "${names[1]}" "$port2")" "$filled"
    done
    # The copies can agree before west pulls: each node's own migration makes the same rows.
    check "west's next pull works" wait_until 180 pull_works
    check "a discovery on east finds Primary interfaces by their description" \
        on east vakr inventory rediscover "$device" --wait
    check "east shows some" some_primary east
    check "west copies them" wait_until 180 converged
    check "west shows the same" equals "$(tiers_of east)" "$(tiers_of west)"
    tiers_of west | indent
}
pull_works() {
    on west cat /var/lib/vakr/replication/metadata-pull.json | python3 -c \
        'import json, sys; sys.exit(json.load(sys.stdin)["last_error"] is not None)'
}
some_primary() { tiers_of "$1" | awk -F'\t' '$1 == "primary" && $2 > 1 {ok = 1} END {exit !ok}'; }
