# MPOS-T06 of tests/system/mpos/run.sh: updating a pair, one node at a time (E.13
# decision 6, E.42 decision 15). Sourced after lib.sh and promote.sh. Runs instead of
# the other phases, only when MPOS_OLD_DEB names the package that both nodes start on.
#
#  1. On the old release, mark an interface High priority on east; before 0.10, give a
#     second one a download rate alone. West copies them.
#  2. Update one node (MPOS_UPDATE_FIRST: primary or peer). Its migration fills the blank
#     upload rate (metadata migration 0014). Copying stops, and west says why; both nodes go
#     on showing every device Active, and the other node keeps its copy. With the primary
#     updated first, east sets a third device to Ping (metadata migration 0015), and the old
#     peer keeps it as it was. An update with no metadata migration leaves both nodes on one
#     schema, so west goes on copying, the Ping state too (E.13 decision 6). From 0.12.0 on,
#     each node goes on copying the other's observations (E.57 decision 12).
#  3. Update the other node; with the peer updated first, east now sets the Ping state. The
#     copies agree again: High priority, both rates, and the Ping state, on both.
# shellcheck shell=bash
# shellcheck disable=SC2154  # names, window: from run.sh

# shellcheck disable=SC2016  # ${Version} is dpkg-query's field, not the shell's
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
state_of() { on "$1" "${PROBE[@]}" state "$2"; }
set_ping() {
    # set_ping DEVICE: Ping on east through inventory.toml, which manages the fleet. The file
    # writes its own layer of the state from metadata schema 16 on, and vakr's own before (E.45 #2), so the
    # probe reads the state that counts.
    on_sh east "sed -i '/^name = \"$1\"$/a admin_state = \"ping\"' /etc/vakr/inventory.toml" &&
        on east vakr inventory apply >/dev/null
}
if_rates() {
    # if_rates CHECK...: a check of metadata migration 0014, from a release that takes a lone
    # rate. From 0.10 on, a lone rate needs a port speed (E.41 #18), so nothing is left to fill.
    [ "$rates" = 0 ] || check "$@"
}
discovered() {
    # discovered DEVICE...: east knows at least one interface of each; the probe prints None for none.
    local name port
    for name in "$@"; do
        port=$(port_of "$name") && [ -n "$port" ] && [ "$port" != None ] || return 1
    done
}
tiers_of() { on "$1" "${PROBE[@]}" tiers; }
has_tier() { tiers_of "$1" | awk -F'\t' -v t="$2" -v n="$3" '$1 == t && $2 == n {ok = 1} END {exit !ok}'; }
metadata_schema() {
    # metadata_schema NODE: the schema version of the node's metadata.db.
    on "$1" vakr db status metadata | awk '$1 == "schema:" {print $2; exit}'
}
pull_says_why() {
    # The peer's record of its metadata pull names both schemas and the way out.
    on west cat /var/lib/vakr/replication/metadata-pull.json | grep -q "run the same vakr release on both"
}
polls_on() {
    # polls_on NODE: the node's own collector stores new polls.
    local before
    before=$(poll_rows "$1") && wait_until 180 grew "$1" "$before"
}

observations_cross() {
    # observations_cross FROM TO: TO comes to hold every observation that FROM's own collector
    # has made by now (MPOS-004). From 0.12.0 on, each release reads the health reports of the
    # next one (E.45 #39), and an updated node leaves out the drops for an older partner (E.57).
    local own snap
    own=$(own_collector "$1") && snap=$(on "$1" "${PROBE[@]}" rows) &&
        wait_until 180 covers "$2" "$snap" "$own"
}

mpos_t06() {
    local first=east second=west device=${names[0]} pinged=${names[2]} port port2 old_high=high rates=1
    local schema_a schema_b
    local lone=$'100000000\tNone' filled=$'100000000\t100000000'
    [ "${MPOS_UPDATE_FIRST:-primary}" = peer ] && first=west second=east
    section "MPOS-T06: update ${MPOS_UPDATE_FIRST:-primary} first; the peer never reads another schema"
    old_version=$(version_on east)
    # Until 0.9.0, High priority was stored as primary (configuration migration 3 to 4).
    dpkg --compare-versions "$old_version" lt 0.9.0 && old_high=primary
    dpkg --compare-versions "$old_version" ge 0.10 && rates=0  # 0.10 and every later release
    # A device is Active before its interfaces are discovered.
    check "old release: east discovered two devices" wait_until 300 discovered "${names[0]}" "${names[1]}"
    port=$(port_of "$device")
    check "old release: $device $port is marked High priority on east" \
        on east vakr interface annotate "$device" "$port" --high-priority
    port2=$(port_of "${names[1]}")
    [ "$rates" = 0 ] && skip "metadata migration 0014" "$old_version refuses a lone rate (E.41 #18)"
    if_rates "old release: ${names[1]} $port2 gets a download rate alone on east" \
        on east vakr interface annotate "${names[1]}" "$port2" --down-mbps 100
    check "old release: west copies the changes" wait_until 180 converged
    check "old release: the mark is stored as $old_high" has_tier west "$old_high" 1
    if_rates "old release: the upload rate stays blank" \
        equals "$(rates_of west "${names[1]}" "$port2")" "$lone"

    check "$first updates from $old_version" update_node "$first"
    schema_a=$(metadata_schema "$first") schema_b=$(metadata_schema "$second")
    if [ -n "$schema_a" ] && [ "$schema_a" = "$schema_b" ]; then
        # Two nodes exchange metadata on the same schema, whatever their releases (E.13 #6).
        check "west goes on copying: both hold metadata schema $schema_a" wait_until 180 pull_works
    else
        check "west says why it copies nothing" wait_until 180 pull_says_why
    fi
    check "$first stores the mark as high" has_tier "$first" high 1
    check "$second keeps it as $old_high" has_tier "$second" "$old_high" 1
    if_rates "$first fills the upload rate (metadata migration 0014)" \
        equals "$(rates_of "$first" "${names[1]}" "$port2")" "$filled"
    if_rates "$second keeps it blank" equals "$(rates_of "$second" "${names[1]}" "$port2")" "$lone"
    for node in east west; do
        check "$node goes on polling" polls_on "$node"
        check "$node shows all $DEVICE_COUNT devices Active" wait_until 180 all_active "$node"
    done
    if dpkg --compare-versions "$old_version" ge 0.12; then
        check "$second, on the old release, goes on copying $first's observations" \
            observations_cross "$first" "$second"
        check "$first goes on copying $second's observations" observations_cross "$second" "$first"
    fi
    if [ "$first" = east ]; then
        # Values that the old release does not know: Primary in its new meaning, and Ping.
        check "east marks a second interface Primary" on east vakr interface annotate \
            "${names[1]}" "$(port_of "${names[1]}")" --interest primary
        check "east sets $pinged to Ping in its inventory file (metadata migration 0015)" set_ping "$pinged"
        if [ -n "$schema_a" ] && [ "$schema_a" = "$schema_b" ]; then
            check "west copies them on the same schema" wait_until 180 converged
            check "and has $pinged in Ping" equals "$(state_of west "$pinged")" ping
        else
            hold 75 "one metadata pull of the old peer"
            check "west still holds the copy from before" has_tier west "$old_high" 1
            if_rates "and its blank upload rate" equals "$(rates_of west "${names[1]}" "$port2")" "$lone"
            check "and $pinged stays enabled" equals "$(state_of west "$pinged")" enabled
        fi
    fi

    check "$second updates from $old_version" update_node "$second"
    if [ "$first" = west ]; then
        check "east sets $pinged to Ping in its inventory file (metadata migration 0015)" set_ping "$pinged"
    fi
    check "the two copies agree again" wait_until 300 converged
    check "the mark is High priority on east" has_tier east high 1
    check "the mark is High priority on west" has_tier west high 1
    for node in east west; do
        if_rates "$node has both rates" equals "$(rates_of "$node" "${names[1]}" "$port2")" "$filled"
        check "$node has $pinged in Ping" equals "$(state_of "$node" "$pinged")" ping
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
