# What tests/system/hirdir/run.sh checks, in this order (CFG-025, blueprint E.43).
# Sourced after lib.sh. Each phase goes on from the state that the one before it left.
# The numbers are decisions of E.43.
# shellcheck shell=bash
# shellcheck disable=SC2154,SC2034  # tokens: from run.sh; DEVICE_COUNT: for all_active

applies() { on "$1" vakr inventory pull && on "$1" vakr inventory apply; }
match() { on east vakr inventory match "$(hirdir hid "$1")" "${@:2}"; }
same_device() {
    # same_device NODE NAME ID: the name belongs to the device that had this ID before.
    has "$1" "$2" id "$3"
}
no_poll_missed() {
    # no_poll_missed ID SINCE: both collectors polled it every 30 s, and still do.
    local name longest
    for name in east west; do
        longest=$(node "$name" gap "$1" "$2") && [ "$longest" -le 45 ] || return 1
    done
}
all_taken() {
    # all_taken NODE COUNT: hirdir took every row of a report.
    local out
    out=$(on "$1" vakr inventory report) && grep -qF "reported $2 device" <<<"$out" &&
        ! grep -qF "did not take" <<<"$out"
}
says_nothing_of() {
    # says_nothing_of NODE NAME: the report has rows, and none of this device.
    local out
    out=$(on "$1" vakr inventory report --dry-run) && grep -qF "  lab-rtr-01: " <<<"$out" &&
        ! grep -qF "$2" <<<"$out"
}
reports() {
    # reports NODE NAME STATUS: send one, and look at the device in hirdir.
    on "$1" vakr inventory report && in_hirdir "$2" 5 "$3"
}
reports_state() {
    # reports_state NODE NAME STATE: send one; hirdir holds vakr's own state on the registration.
    on "$1" vakr inventory report && in_hirdir "$2" 7 "$3"
}
pinged() {
    # pinged NODE ID SINCE: the node's collector polled the device by ICMP alone once since then.
    local ping
    read -r ping _ < <(node "$1" polled "$2" "$3") && [ "$ping" -ge 1 ]
}
icmp_alone() {
    # icmp_alone NODE ID SINCE: two polls or more since then, each by ICMP alone and with the
    # Maintenance mark, and not one SNMP request or interface counter.
    local ping marked snmp counters
    read -r ping marked snmp counters < <(node "$1" polled "$2" "$3") &&
        [ "$ping" -ge 2 ] && [ "$marked" = "$ping" ] && [ "$snmp" = 0 ] && [ "$counters" = 0 ]
}
seen_as() {
    # seen_as NODE NAME: send a report; hirdir holds the hardware that the simulator gives the
    # device, as fleet.py wrote it in seen/NAME (P-336).
    on "$1" vakr inventory report &&
        [ "$(hirdir hardware "$2")" = "$(cat "$work/fleet/seen/$2")" ]
}
snmp_again() {
    # snmp_again NODE ID SINCE: the node's collector sent the device an SNMP request since then.
    local snmp
    read -r _ _ snmp _ < <(node "$1" polled "$2" "$3") && [ "$snmp" -ge 1 ]
}

joining() {
    section "a vakr that runs already joins hirdir (META-019, #8 to #12, #28)"
    DEVICE_COUNT=3
    check "both nodes show vakr's own three devices Active" wait_until 300 all_active east
    check "somebody typed a circuit" wait_until 120 on east vakr interface annotate edge1 \
        GigabitEthernet0/0/0 --wan-circuit --carrier "Example Carrier" \
        --carrier-circuit-id CKT/EXC-0002 --port-mbps 1000 --down-mbps 100
    edge=$(node east get edge1 id)
    joined=$(date +%s)
    for name in east west; do
        check "$name: [inventory.source] and both tokens pass the check" configure_source "$name" review
    done
    check "east pulls the bundle over HTTPS" on east vakr inventory pull
    check "west refuses, and names the primary (#19)" says "this node is a peer" on west vakr inventory pull
    check "the plan adds no device that vakr may have already" \
        says "vakr may have this device already: 'edge1'" on east vakr inventory plan
    check "nothing is joined before a person confirms it" has east edge1 hid -
    check "--all confirms the devices, where only the name differs" \
        says "matched device 'edge1': lab-rtr-01" on east vakr inventory match --all
    check "a person pairs a region that was not proposed" match "Lab region" Lab
    check "a person confirms the site" match "Lab Alpha"
    check "a person confirms the circuit that has another rate" match EXC-0002
    check "the file keeps vakr's own device" on east install -m 0644 /work/fleet/after.toml /etc/vakr/inventory.toml
    check "the plan is applied" on east vakr inventory apply
    check "edge1 is lab-rtr-01 now, with its ID" same_device east lab-rtr-01 "$edge"
    check "its credential and its comment stay" \
        equals "$(node east get lab-rtr-01 credential_ref comment)" "lab typed in vakr"
    check "its circuit has hirdir's rates" says "CKT/EXC-0002 300 30" node east circuits lab-rtr-01
    check "a new device has the default credential" has east lab-rtr-03 credential_ref lab
    check "a device whose box is not ticked is not in vakr" not_on east lab-spare-01
}

polling_on() {
    section "the new devices are polled, and their circuit lands (META-018, #24, #25)"
    check "a report right after the apply has no status yet (#31)" says "6 no status" on east vakr inventory report
    check "and confirms each registration, with vakr's ID" in_hirdir lab-rtr-01 4 "$edge"
    check "west is cut off from lab-rtr-04" nft_drop west lab_west "${DEV_PREFIX}43"
    check "the circuit lands on both devices once they were discovered" \
        wait_until 240 lands CKT/EXC-0001
    check "the A end has the rates as hirdir writes them" \
        says "CKT/EXC-0001 200 50" node east circuits lab-rtr-03
    check "so has the Z end: no turn (E.43 #25)" says "CKT/EXC-0001 200 50" node east circuits lab-rtr-04
    check "the matched device missed no poll on either node" no_poll_missed "$edge" "$joined"
    check "west has the same inventory" wait_until 120 converged
}
lands() { applies east && node east circuits lab-rtr-03 | grep -q "$1" && node east circuits lab-rtr-04 | grep -q "$1"; }

reporting() {
    section "hirdir shows what vakr sees (META-023, #30 to #32)"
    check "unreachable: nothing answers at lab-dead-01" wait_until 300 reports east lab-dead-01 unreachable
    check "online: lab-rtr-01" wait_until 120 reports east lab-rtr-01 online
    check "degraded: only east reaches lab-rtr-04, so west's readings count" \
        wait_until 120 reports east lab-rtr-04 degraded
    check "online: the stack, as one device" wait_until 60 in_hirdir lab-stk-01 5 online
    check "and hirdir has it as a stack" in_hirdir lab-stk-01 2 stack
    check "the report says nothing of vakr's own device" says_nothing_of east solo-rtr
    check "west reaches lab-rtr-04 again" nft_clear west lab_west
}

hardware_seen() {
    section "hirdir shows the hardware that vakr sees (ADR-038, P-336, E.46 #58)"
    check "lab-rtr-01: the PID and serial number from ENTITY-MIB" wait_until 300 seen_as east lab-rtr-01
    check "lab-stk-01: each switch of the stack of three, with its role" \
        wait_until 60 seen_as east lab-stk-01
    check "lab-rtr-04 has no ENTITY-MIB: no PID and no serial number" seen_as east lab-rtr-04
}

model_known() {
    section "vakr recognizes a device's model from hirdir's catalog (ADR-038 phase 1b, E.47)"
    local version pid
    version=$(dpkg-deb -f "$work/hirdir.deb" Version)
    if dpkg --compare-versions "$version" lt 0.9.28; then
        skip "the catalog end to end" "hirdir $version writes no catalog in its bundle (contract 1.2.0)"
        return 0
    fi
    read -r _ _ pid _ <"$work/fleet/seen/lab-stk-01"
    check "hirdir's catalog has the stack's model" hirdir model "$pid"
    check "east pulls the bundle, and keeps the catalog" on east vakr inventory pull
    for name in east west; do
        check "$name: lab-stk-01 is recognized by its PID" \
            wait_until 120 says_quietly "Model: $pid (" on "$name" vakr device hardware lab-stk-01
    done
}

watching_by_ping() {
    section "hirdir watches a device by ping only, and vakr puts it in Maintenance (META-021, META-023, E.45 #1, #11, #13)"
    local id since version
    version=$(dpkg-deb -f "$work/hirdir.deb" Version)
    if dpkg --compare-versions "$version" lt 0.9.27; then
        skip "the two states end to end" "hirdir $version has no Watch and refuses vakr's own state"
        return 0
    fi
    id=$(node east get lab-rtr-01 id)
    check "hirdir watches lab-rtr-01 by ping only" hirdir watch lab-rtr-01 ping
    check "the plan is applied" applies east
    check "vakr holds ping as hirdir's state" has east lab-rtr-01 source_admin_state ping
    check "a person in vakr puts it in Maintenance" on east vakr device state maintenance lab-rtr-01
    check "vakr's own state is Maintenance" has east lab-rtr-01 own_admin_state maintenance
    check "Ping counts, the stricter of the two (#1)" has east lab-rtr-01 admin_state ping
    since=$(date +%s)
    for name in east west; do
        check "$name: its collector takes the change" wait_until 180 pinged "$name" "$id" "$since"
    done
    since=$(date +%s)
    for name in east west; do
        check "$name: ICMP alone, with the Maintenance mark, no SNMP request" \
            wait_until 120 icmp_alone "$name" "$id" "$since"
    done
    check "the report gives vakr's own state (#13)" \
        on_sh east "vakr inventory report --dry-run | grep -qE '^  lab-rtr-01: .*; state maintenance(;|\$)'"
    check "hirdir holds it on the registration" wait_until 60 reports_state east lab-rtr-01 maintenance
    check "hirdir watches lab-rtr-01 in full again" hirdir watch lab-rtr-01 full
    check "the plan is applied again" applies east
    check "a person in vakr sets it Active again" on east vakr device state enabled lab-rtr-01
    check "it is polled in full" has east lab-rtr-01 admin_state enabled
    since=$(date +%s)
    for name in east west; do
        check "$name: SNMP polling starts again" wait_until 180 snmp_again "$name" "$id" "$since"
    done
    check "hirdir holds vakr's state as Active" wait_until 60 reports_state east lab-rtr-01 enabled
}

by_the_timer() {
    section "the hourly unit, under its hardening (META-022, #14, #19)"
    check "on west it does nothing, and succeeds" sync_once west
    check "and says why" unit_said west "nothing to do: this node is a peer"
    check "hirdir renames lab-rtr-02" hirdir rename lab-rtr-02 lab-rtr-two
    check "with apply = review, it pulls and reports" sync_once east
    check "and leaves the plan to a person" has east lab-rtr-02 admin_state enabled
    for name in east west; do
        check "$name: apply = auto" configure_source "$name" auto
        # Every minute in place of every hour; otherwise the timer is the package's.
        on_sh "$name" "mkdir -p /etc/systemd/system/vakr-inventory.timer.d && printf \
            '[Timer]\nOnCalendar=\nOnCalendar=*:*:00\nRandomizedDelaySec=0\n' \
            >/etc/systemd/system/vakr-inventory.timer.d/lab.conf && systemctl daemon-reload"
        check "$name: the timer is on" on "$name" systemctl enable --now vakr-inventory.timer
    done
    check "the timer applies the new name by itself" wait_until 150 has east lab-rtr-two admin_state enabled
    check "vakr check health finds nothing wrong with it" says "inventory_source: pulled" on east vakr check health
    for name in east west; do on "$name" systemctl stop vakr-inventory.timer; done
    check "with the timer off, vakr check health warns" says "vakr-inventory.timer is off" on east vakr check health
}

replacing() {
    section "other hardware takes the place of a device (META-018, #7, #31)"
    local id since
    id=$(node east get lab-rtr-03 id)
    since=$(date +%s)
    check "hirdir replaces lab-rtr-03, at another address" hirdir replace lab-rtr-03 "${DEV_PREFIX}44"
    check "the old hardware answers no more" on sim ip addr del "${DEV_PREFIX}42/24" dev eth0
    check "before the apply, the report confirms it without a status" \
        on_sh east "vakr inventory pull && vakr inventory report --dry-run | grep -qxE '  lab-rtr-03: no status(; state enabled)?'"
    check "the unit applies it" sync_once east
    check "the device keeps its ID" same_device east lab-rtr-03 "$id"
    check "it has the key of the new hardware" has east lab-rtr-03 hid "$(hirdir hid lab-rtr-03)"
    check "and its address" has east lab-rtr-03 poll_address "${DEV_PREFIX}44"
    check "no reading of the old hardware is reported for the new one" in_hirdir lab-rtr-03 5 None
    check "two minutes later it is online" wait_until 240 reports east lab-rtr-03 online
    check "the circuit is still on it" says "CKT/EXC-0001 200 50" node east circuits lab-rtr-03
    check "and it missed no poll on either node" no_poll_missed "$id" "$since"
}

clearing() {
    section "a box is cleared, and ticked again (META-018)"
    local id
    id=$(node east get lab-rtr-04 id)
    check "the box of lab-rtr-04 is cleared" hirdir untick lab-rtr-04
    check "the unit stops one device without a question" sync_once east
    check "the device is disabled" has east lab-rtr-04 admin_state disabled
    check "the report doesn't register it again (#31)" in_hirdir lab-rtr-04 3 removed
    check "the box is ticked again" hirdir tick lab-rtr-04
    check "the unit takes the device up again" sync_once east
    check "it is polled" has east lab-rtr-04 admin_state enabled
    check "with its ID, and so with its history" same_device east lab-rtr-04 "$id"
    check "hirdir has it as registered" in_hirdir lab-rtr-04 3 registered
}

many_stops() {
    section "a plan that stops many devices waits for a person (META-022, #14)"
    local three="lab-rtr-01, lab-rtr-04, lab-stk-01"
    check "three boxes are cleared" hirdir untick lab-rtr-01 lab-rtr-04 lab-stk-01
    check "the unit fails" fails sync_once east
    check "nothing of the plan is applied" has east lab-rtr-01 admin_state enabled
    check "vakr check health names the three" says "$three" on east vakr check health
    check "--yes is refused: the bundle is newer than the last plan" \
        says "this bundle is newer" on east vakr inventory apply --yes
    check "a person reads the plan" on east vakr inventory plan
    check "without a terminal, apply is refused" fails on east vakr inventory apply
    check "--yes applies it" on east vakr inventory apply --yes
    check "the three are disabled" has east lab-stk-01 admin_state disabled
    check "the boxes are ticked again" hirdir tick lab-rtr-01 lab-rtr-04 lab-stk-01
    check "and the unit starts them, which needs no question" sync_once east
    check "the three are polled" has east lab-stk-01 admin_state enabled
}

hirdir_stops() {
    section "hirdir stops, or hangs, at each step (META-017, META-023, #32)"
    local id since
    id=$(node east get lab-rtr-two id)
    since=$(date +%s)
    on hirdir systemctl stop hirdir
    check "stopped before the pull: the unit fails" fails sync_once east
    check "and vakr check health says why" says "the last pull from hirdir failed" on east vakr check health
    on hirdir systemctl start hirdir
    check "hirdir answers again" wait_until 60 hirdir seen
    check "the next run is well" sync_once east
    on hirdir systemctl set-property --runtime hirdir-worker.service CPUQuota=3%
    hirdir interrupt &
    check "killed in the middle of an apply: the unit fails" fails sync_once east
    check "it was in the middle" wait $!
    check "and vakr check health says why" says "hirdir gave up on the report" on east vakr check health
    on hirdir systemctl set-property --runtime hirdir-worker.service CPUQuota=
    check "the next run is well" sync_once east
    on hirdir systemctl kill --signal=STOP hirdir.service
    check "hanging: the unit gives up" fails sync_once east
    check "and vakr check health says that hirdir did not answer" \
        on_sh east "vakr check health | grep -Eq 'the last pull from hirdir failed: .*(took longer than|timed out)'"
    on hirdir systemctl kill --signal=CONT hirdir.service
    check "hirdir answers again" wait_until 60 hirdir seen
    check "the next run is well" sync_once east
    check "polling went on all the while on both nodes" no_poll_missed "$id" "$since"
}

losing_the_primary() {
    section "the primary is lost, and comes back (ADR-024, #7, #14, #19)"
    check "west has the same inventory" wait_until 120 converged
    docker stop --time 5 "$(container_of east)" >/dev/null
    check "west is promoted" promote_west
    check "west's unit applies nothing before a person did" fails sync_once west
    check "and says so" unit_said west "nobody has applied a plan on this node yet"
    check "its report reached hirdir" unit_said west "reported 6 devices"
    on west install -m 0644 /work/fleet/after.toml /etc/vakr/inventory.toml
    check "a person applies the plan on west" on west vakr inventory apply
    check "then west's unit works alone" sync_once west
    docker start "$(container_of east)" >/dev/null
    check "east comes back, still as a primary" wait_systemd east
    check "east: HTTPS in front of it again" tls_terminator east "$EAST_INTER"
    check "east finds that west took over" wait_until 180 health_says east "two primaries"
    check "a new device is ticked" hirdir tick lab-spare-01
    check "east's unit does nothing" sync_once east
    check "and says why" unit_said east "this node looks like the old primary"
    check "vakr check health says that east doesn't follow hirdir" \
        says "this node doesn't follow hirdir any more" on east vakr check health
    check "the new device is not on east" not_on east lab-spare-01
    check "west's unit adds it" sync_once west
    check "hirdir has west's ID for it" in_hirdir lab-spare-01 4 "$(node west get lab-spare-01 id)"
    # East doesn't get west's changes, so it may poll what a device was before (#31).
    check "east is cut off from lab-rtr-01" nft_drop east lab_east "${DEV_PREFIX}40"
    check "west knows that only west reaches it" \
        wait_until 240 says_quietly "Reachable from west only" on west vakr status lab-rtr-01
    check "and reports it online: the old primary's readings don't count" \
        says "  lab-rtr-01: online" on west vakr inventory report --dry-run
    check "east reaches it again" nft_clear east lab_east
    check "east is demoted" demote_east
    check "both nodes have one inventory again" wait_until 180 converged
    check "every row of the report is taken" all_taken west 7
}

leaving() {
    section "vakr leaves hirdir (CFG-024, #33)"
    check "hirdir stops lab-rtr-04 before that" hirdir untick lab-rtr-04
    check "and west's unit applies it" sync_once west
    check "an edit of hirdir's field is refused, with the link to its page" \
        says "$HIRDIR_URL/items/$(hirdir hid lab-rtr-04)" on west vakr device set lab-rtr-04 --name other
    check "adopt is refused while hirdir is the source" fails on west vakr inventory adopt
    for name in east west; do
        on "$name" rm /etc/vakr/conf.d/60-hirdir.toml
        on "$name" systemctl restart vakr-api.service
    done
    check "the fields stay closed until adopt" \
        says "run \`vakr inventory adopt\` first" on west vakr device set lab-rtr-04 --name other
    check "adopt gives every record back" \
        says "vakr manages 2 circuits, 1 region, 2 sites, 7 devices again" on west vakr inventory adopt
    check "an admin can change the name" on west vakr device set lab-rtr-04 --name other
    check "the device that hirdir stopped stays stopped" has west other admin_state disabled
    check "and the others are polled" has west lab-rtr-01 admin_state enabled
    check "the unit has nothing to do" sync_once west
    check "and says so" unit_said west "no inventory source"
}

no_token_leaked() {
    section "no secret is in a log or a kept file (SEC-003)"
    local secret
    while IFS= read -r secret; do
        # shellcheck disable=SC2016  # the node's shell expands it
        for name in east west; do
            check "$name: not this one" on_in "$name" bash -c 'read -r secret && [ -n "$secret" ] &&
                ! { journalctl --no-pager; cat /var/lib/vakr/inventory/*; } | grep -qF -- "$secret"' \
                <<<"$secret"
        done
    done < <(sed -n 's/^hirdir.* = "\(.*\)"$/\1/p' <<<"$tokens"
        sed -n 's/^community = "\(.*\)"$/\1/p' "$work/fleet/credentials.toml")
}
