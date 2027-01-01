# MPOS-T07 of tests/system/mpos/run.sh: a device that only west reaches (MPOS-009, MPOS-010,
# ADR-042, Appendix E.84). Sourced after lib.sh and phases.sh. Needs MPOS_FEATURES naming
# roles and replication. The simulator answers at ONE_SIDE_IP too, beside the fleet.
#
#  1. East can't hear the device. An admin adds it on east, the primary. It reads
#     "Reachable from west only", and has no interfaces: east can't discover it.
#  2. The admin turns east off for it. West discovers it and hands that over. East stores its
#     interfaces, and a page of east shows its traffic, with west's name.
#  3. East sends nothing to it any more, and the state names no side as unreachable.
# shellcheck shell=bash
# shellcheck disable=SC2154  # names, window: from run.sh

ONE_SIDE=one-side

label_on_east() {
    # label_on_east TEXT: the device's state on east is TEXT.
    [ "$(status_of east | awk -F'\t' -v n="$ONE_SIDE" '$1 == n {print $3}')" = "$1" ]
}
reads_well_on_east() {
    # The device is active on east, and no side is named as the only one that reaches it.
    status_of east | awk -F'\t' -v n="$ONE_SIDE" \
        '$1 == n {found = 1; if ($2 != "active" || $3 ~ /Reachable from/) bad = 1}
         END {exit !(found && !bad)}'
}
cut_east_from_it() {
    # Replies never reach east, as across a firewall; a counter sees what east still sends.
    nft_drop east mpos_one_side "$ONE_SIDE_IP" &&
        on_sh east "nft add counter inet mpos_one_side sent && \
            nft 'add chain inet mpos_one_side out { type filter hook output priority 0; policy accept; }' && \
            nft add rule inet mpos_one_side out ip daddr $ONE_SIDE_IP counter name sent"
}
packets_to_it() {
    # packets_to_it: how many packets east has sent to the device since the last reset.
    on east nft list counter inet mpos_one_side sent | grep -o 'packets [0-9]*' | cut -d' ' -f2
}
sent_some() { [ "$(packets_to_it)" -gt 0 ]; }
sent_none() { [ "$(packets_to_it)" -eq 0 ]; }
has_no_port() { [ "$(on east "${PROBE[@]}" port "$ONE_SIDE")" = None ]; }
has_ports() {
    local port
    port=$(on east "${PROBE[@]}" port "$ONE_SIDE") && [ -n "$port" ] && [ "$port" != None ]
}
traffic_from_west() {
    # The device's page on east: west's figures, with at least one rate.
    on east "${PROBE[@]}" figures "$ONE_SIDE" | awk -F'\t' '{ok = $1 == "west" && $2 > 0} END {exit !ok}'
}

mpos_t07() {
    section "MPOS-T07: a device that only west reaches, from the choice to its traffic on east"
    if ! { has_feature roles && has_feature replication; }; then
        skip "west discovers what east does not read, and east shows it" "needs MPOS_FEATURES=roles,replication"
        return
    fi
    local began
    check "replies of $ONE_SIDE_IP never reach east" cut_east_from_it
    check "an admin adds the device on east" on east vakr device add "$ONE_SIDE" "$ONE_SIDE_IP" \
        --credential "${names[0]}" --interval 30s
    check "east reads \"Reachable from west only\"" wait_until 300 label_on_east "Reachable from west only"
    check "east sends to it, and knows no interface of it" eval "sent_some && has_no_port"
    check "the admin turns east off for it" on east vakr device collector east off "$ONE_SIDE"
    began=$SECONDS
    check "east has its interfaces, which west discovered" wait_until 480 has_ports
    echo "      from the choice to the interfaces: $((SECONDS - began)) s"
    check "its page on east shows west's traffic" wait_until 300 traffic_from_west
    echo "      from the choice to the traffic: $((SECONDS - began)) s"
    check "east's count of packets to it starts again" on east nft reset counter inet mpos_one_side sent
    hold "$window" "what east sends to it now"
    check "east sent it nothing" sent_none
    check "it is active on east, and no side is named as the only one" reads_well_on_east
    check "the admin retires it, and east hears it again" eval \
        "on east vakr device remove '$ONE_SIDE' && nft_clear east mpos_one_side"
}
