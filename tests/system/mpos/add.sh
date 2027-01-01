# MPOS-T12 of tests/system/mpos/run.sh: add the second collector (MPOS-013, ADR-042,
# Appendix E.90). Sourced after retire.sh, whose device and helpers it takes. Needs
# MPOS_FEATURES naming roles and replication. It is in two parts, with MPOS-T08 between
# them: the first traffic takes minutes, and a check from both collectors needs none.
#
#  1. West is retired, and added again on east with --start off. Its node is built again
#     with the steps that the command printed. Both nodes know one west, with the ID that
#     was printed, and it polls nothing.
#  2. West is turned on for one device, and east off. (MPOS-T08.) East shows its traffic;
#     every other device is Off at west.
#  3. Retired, west's token gets no metadata: west learns that, and polls nothing.
#  4. Added again, On for every device: the pair is whole for MPOS-T05.
# shellcheck shell=bash
# shellcheck disable=SC2153,SC2154  # GONE_SIDE: from retire.sh; DEVICE_COUNT: from run.sh

printed=""
add_west() {
    # add_west MODE: add west on east; what it printed, the token among it, stays in $printed.
    printed=$(on east "${SOON[@]}" collector add west --start "$1") && grep -q '^    vkr_' <<<"$printed"
}
printed_id() { grep -o -- '--collector-id [0-9a-f-]*' <<<"$printed" | cut -d' ' -f2; }
step() {
    # step N: the printed step N as a root shell runs it, with the two addresses filled in.
    sed -nE "s/^  $1\. (There: |Here: )?sudo //p" <<<"$printed" |
        sed "s#https://PRIMARY#https://$EAST_INTER#; s#https://PEER#https://$WEST_INTER#"
}
do_step() {
    # do_step NODE N: run it there, with this stdin. One that fails shows what it said.
    local said
    said=$(on_in "$1" bash -c "$(step "$2")" 2>&1) || {
        shown <<<"step $2 on $1 failed:"
        grep -v vkr_ <<<"$said" | shown  # never a token
        return 1
    }
    printf '%s\n' "$said"
}
build_west() {
    # Take away what made west the node that it was, then do the printed steps, each as it was
    # printed. Only step 3, an editor, is left out: the node still has its credentials. East
    # forgets where west is first, so that step 7 is what brings the way back.
    local n
    for n in 1 2 4 5 6 7 8; do [ -n "$(step "$n")" ] || return 1; done
    on east vakr setup --peer-url '' >/dev/null &&
        on west systemctl stop vakr.target vakr-collector.service vakr-api.service &&
        on west rm -f /var/lib/vakr/metadata.db /var/lib/vakr/metadata.db-wal \
            /var/lib/vakr/metadata.db-shm /var/lib/vakr/collector/identity.json \
            /etc/vakr/secrets/replication.token &&
        on west runuser -u vakr -- vakr db migrate >/dev/null &&
        do_step west 1 </dev/null >/dev/null &&
        sed -n 's/^    \(vkr_.*\)$/\1/p' <<<"$printed" | do_step west 2 &&
        do_step west 4 </dev/null &&
        do_step west 5 </dev/null | grep -o 'vkr_[A-Za-z0-9_-]*' | do_step east 6 &&
        do_step east 7 </dev/null >/dev/null &&
        do_step east 8 </dev/null &&
        wait_until 60 on east systemctl is-active --quiet vakr-collector.service vakr-api.service
}
west_has_the_fleet() { [ "$(status_of west | grep -c .)" -eq $((DEVICE_COUNT + 1)) ]; }
one_west_with_id() {
    # one_west_with_id ID: each node has one west in use, under that ID.
    local node
    for node in east west; do
        on "$node" vakr collector list --json | python3 -c '
import json, sys
found = [c["id"] for c in json.load(sys.stdin)["collectors"]
         if c["position"] == "west" and c["standing"] != "retired"]
sys.exit(found != [sys.argv[1]])' "$1" || return 1
    done
}
off_at_west() { [ "$(status_of east | grep -c 'west=Off')" -eq "$DEVICE_COUNT" ]; }
retired_west() {
    # Stop west and retire it on east; what east says is left to do is in $left.
    on west systemctl stop vakr-collector.service && sleep 6 &&
        left=$(on east "${SOON[@]}" collector retire west)
}

mpos_t12_first() {
    section "MPOS-T12: west is added with --start off, and built with the printed steps (MPOS-013)"
    if ! { has_feature roles && has_feature replication; }; then
        skip "a collector is added" "needs MPOS_FEATURES=roles,replication"
        return
    fi
    local left="" id
    check "west is retired" retired_west
    indent <<<"$left"
    check "its token has another label, and east names it" grep -qF mpos-west <<<"$left"
    check "the admin revokes that token" on east vakr replication token revoke mpos-west
    check "west is added, Off for each device" add_west off
    id=$(printed_id)
    check "a third collector is refused" \
        told east "vakr has two positions" vakr collector add north
    check "its node is built with the printed steps" build_west
    check "west has the ID that was printed" test "$(own_collector west)" = "$id"
    check "west copies the fleet" wait_until 180 west_has_the_fleet
    check "both nodes know one west, with that ID" wait_until 90 one_west_with_id "$id"
    hold 45 "what west polls now"
    check "west polled nothing" test "$(polls_of "$id")" -eq 0
    check "the admin turns west on for $GONE_SIDE, and east off" eval \
        "on east vakr device collector west on '$GONE_SIDE' && on east vakr device collector east off '$GONE_SIDE'"
}

mpos_t12_second() {
    section "MPOS-T12: its traffic on east, and retired with its token"
    if ! { has_feature roles && has_feature replication; }; then
        skip "a collector's token ends with it" "needs MPOS_FEATURES=roles,replication"
        return
    fi
    # shellcheck disable=SC2034  # one_side.sh's helpers look at this device
    local ONE_SIDE=$GONE_SIDE
    local left="" id
    check "the page of $GONE_SIDE on east shows west's traffic" wait_until 480 traffic_from_west
    check "every other device is Off at west" off_at_west
    check "the admin turns east on for it again" on east vakr device collector east on "$GONE_SIDE"
    check "west is retired" retired_west
    indent <<<"$left"
    check "its token is revoked" grep -qF "its replication token is revoked" <<<"$left"
    check "west's collector starts again" on west systemctl start vakr-collector.service
    check "west learns that it is retired" wait_until 120 warns_of_it west "so it polls nothing"
    check "west got no metadata for it" told west collector_retired vakr replication status

    check "west is added again, On for every device" add_west on
    id=$(printed_id)
    check "the admin retires $GONE_SIDE" on east vakr device remove "$GONE_SIDE"
    check "its node is built again" build_west
    check "west has the new ID" test "$(own_collector west)" = "$id"
    check "west shows all $DEVICE_COUNT devices Active" wait_until 300 all_active west
}
