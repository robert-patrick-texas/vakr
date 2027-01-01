# MPOS-T04, T01, T03 and T02 of tests/system/mpos/run.sh, the group cut, in this order
# (blueprint 27.5). Sourced after lib.sh. T03 is checked during the cut of T01.
#
# docs/development/two-position-tests.md lists what each wait and each hold proves.
# shellcheck shell=bash
# shellcheck disable=SC2154  # names, cut_names, kept_names, partition, quiet, limit: from run.sh

NEEDS_A="needs MPOS_FEATURES=roles"
NEEDS_B="needs MPOS_FEATURES=replication"

# --- small predicates ------------------------------------------------------------

ms_between() {
    # ms_between LATENCY POSITION LO HI: that position's median RTT is in [LO, HI] ms.
    awk -F'\t' -v p="$2" -v lo="$3" -v hi="$4" \
        '$1 == p && $3 != "none" && $3 + 0 >= lo && $3 + 0 <= hi {ok = 1} END {exit !ok}' <<<"$1"
}
one_series_each() {
    # one_series_each LATENCY: no position or collector appears twice (nothing merged or split).
    [ -n "$1" ] && [ "$(cut -f1 <<<"$1" | sort | uniq -d)" = "" ] &&
        [ "$(cut -f2 <<<"$1" | sort | uniq -d)" = "" ]
}
both_series() {
    # both_series LATENCY: east and west are separate series, each with its own RTT.
    one_series_each "$1" && ms_between "$1" east 0 15 && ms_between "$1" west 45 90
}
three_probes_each() {
    # three_probes_each DEVICE: on each node, each position that it can know has three probes or
    # more, so two whole poll intervals went into the medians and the series.
    local node lines known=1
    has_feature replication && known=2
    for node in east west; do
        lines=$(on "$node" "${PROBE[@]}" latency "$1") || return 1
        [ "$(awk -F'\t' '$4 >= 3' <<<"$lines" | grep -c .)" -ge "$known" ] || return 1
    done
}
missed=""
every() {
    # every NODE TEST ARG DEVICE...: on one read of NODE's status, TEST holds for each device:
    # own_down (NODE's own position reads down), active, or composite (its label is ARG).
    # Leaves the devices it fails for in $missed.
    local node=$1 test=$2 arg=$3 lines name line
    shift 3
    missed=""
    lines=$(status_of "$node") || return 1
    for name in "$@"; do
        line=$(awk -F'\t' -v n="$name" '$1 == n' <<<"$lines")
        case $test in
        own_down) cut -f4 <<<"$line" | tr ';' '\n' | sed -n "s/^$node=//p" | grep -qi down ;;
        active) [ "$(cut -f2 <<<"$line")" = active ] ;;
        composite) [ "$(cut -f3 <<<"$line")" = "$arg" ] ;;
        *) return 2 ;;
        esac || missed+=" $name"
    done
    [ -z "$missed" ]
}
check_all() {
    # check_all WHAT NODE TEST ARG DEVICE...: one check of every, naming the devices it fails for.
    local what=$1
    shift
    check "$what" every "$@"
    [ -z "$missed" ] || echo "        not so for:$missed"
}
lag_warns() {
    # lag_warns NODE: vakr check health is WARNING, with the observation lag at least E.13's
    # 5-minute warning and short of its 30-minute critical.
    local out lag
    out=$(on "$1" vakr check health 2>&1)
    [[ $out == "VAKR WARNING - "* ]] || return 1
    lag=$(grep -o 'replication_observation_lag_s=[0-9.]*' <<<"$out" | cut -d= -f2)
    [ -n "$lag" ] && awk -v l="$lag" 'BEGIN {exit !(l >= 300 && l < 1800)}'
}
grew() { [ "$(poll_rows "$1")" -gt "$2" ]; }
no_duplicates() {
    local rows
    rows=$(on "$1" "${PROBE[@]}" rows) && [ -n "$rows" ] && ! awk -F'\t' '$3 != $4' <<<"$rows" | grep -q .
}
own_collector() {
    on "$1" cat /var/lib/vakr/collector/identity.json |
        grep -oE '[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}' | head -1
}
covers() {
    # covers RECEIVER SNAPSHOT COLLECTOR: the receiver holds at least the snapshot's rows
    # of that collector, family by family (MPOS-T02: counts match the source).
    local now
    now=$(on "$1" "${PROBE[@]}" rows) || return 1
    awk -F'\t' -v c="$3" 'NR == FNR {if ($2 == c) have[$1] = $3; next}
        $2 == c {seen++; if ((have[$1] + 0) < $3) bad++} END {exit !(seen && !bad)}' \
        <(echo "$now") <(echo "$2")
}
pull_record() { on "$1" cat /var/lib/vakr/replication/observation-pull.json; }
pulls_of() {
    # pulls_of NODE: how many of its observation pulls succeeded, and how many failed.
    pull_record "$1" | python3 -c '
import json, sys
pulls = json.load(sys.stdin)["pulls"]
print(pulls["ok"], pulls["failed"])'
}
pulled_on() {
    # pulled_on NODE BEFORE: two more pulls succeeded since pulls_of printed BEFORE, and the newest
    # observation of every partner collector is younger than the hold, so they bring what is new.
    pull_record "$1" | python3 -c '
import json, sys
from datetime import UTC, datetime
r, before, limit = json.load(sys.stdin), int(sys.argv[1]), int(sys.argv[2])
now = datetime.now(UTC)
new = r["sources"] and all(
    s["newest_ts"] and (now - datetime.fromisoformat(s["newest_ts"])).total_seconds() < limit
    for s in r["sources"].values())
sys.exit(0 if new and r["pulls"]["ok"] >= before + 2 else 1)' "${2% *}" "$quiet"
}
replication_clean() {
    # replication_clean NODE BEFORE: no pull failed since pulls_of printed BEFORE, and the record
    # shows no error and no gap.
    pull_record "$1" | python3 -c '
import json, sys
r, before = json.load(sys.stdin), int(sys.argv[1])
ok = r["last_error"] is None and r["pulls"]["failed"] == before and r["sources"] and all(
    s["gaps"] == 0 for s in r["sources"].values())
sys.exit(0 if ok else 1)' "${2#* }"
}
peer_refuses_edit() {
    # MPOS-T03: an inventory edit on the peer is refused, and the refusal names the primary.
    local out
    if out=$(on_sh west "sed 's/^interval = .*/&\ncomment = \"edited on the peer\"/' \
        /etc/vakr/inventory.toml >/tmp/edited.toml && vakr inventory apply --file /tmp/edited.toml" 2>&1); then
        return 1
    fi
    grep -qi primary <<<"$out" && grep -q "$EAST_INTER" <<<"$out"
}

# --- the tests -------------------------------------------------------------------

mpos_t04() {
    section "MPOS-T04: 60 ms between positions; each position's latency stays its own (MPOS-008)"
    local device=${names[0]} east_lat west_lat began=$SECONDS
    # Each node pulls the other every 30 s. The checks below say what is missing if this ends early.
    wait_until "$limit" three_probes_each "$device"
    echo "      three probes of each position after $((SECONDS - began)) s"
    east_lat=$(on east "${PROBE[@]}" latency "$device")
    west_lat=$(on west "${PROBE[@]}" latency "$device")
    echo "      $device latency (position, collector, median ms, probes), on east:"
    indent <<<"$east_lat"
    echo "      on west:"
    indent <<<"$west_lat"
    check "east's own median RTT to $device is under 15 ms" ms_between "$east_lat" east 0 15
    check "west's own median RTT to $device is 45 to 90 ms (its 60 ms path)" \
        ms_between "$west_lat" west 45 90
    check "east's history has one series per position" one_series_each "$east_lat"
    check "west's history has one series per position" one_series_each "$west_lat"
    gated replication "$NEEDS_B" "east shows west's series beside its own, each with its own RTT" \
        both_series "$east_lat"
    gated replication "$NEEDS_B" "west shows east's series beside its own, each with its own RTT" \
        both_series "$west_lat"
}

mpos_t01() {
    section "MPOS-T01: ${partition} s partition: east cut from west, west cut from ${#cut_names[@]} devices"
    local east_before west_before lag_what="the replication lag is past 5 minutes, short of 30"
    east_before=$(poll_rows east)
    west_before=$(poll_rows west)
    check "east and west cut from each other" cut_nodes
    check "west cut from ${#cut_names[@]} devices" cut_west_devices
    # A fixed time: nothing that a node still reaches may go down, and the backlog has to grow.
    hold "$partition" "the partition"
    check "east still shows every device Active" all_active east
    check_all "west sees each of the ${#cut_names[@]} cut devices down from west" \
        west own_down - "${cut_names[@]}"
    check_all "west still sees each of the other ${#kept_names[@]} devices Active" \
        west active - "${kept_names[@]}"
    check "east kept polling through the partition" grew east "$east_before"
    check "west kept polling through the partition" grew west "$west_before"
    # E.13: the lag warns after 5 minutes and is critical after 30; both nodes pull. The cut of a
    # release ends when both warn, so a node gets two minutes more.
    if ! has_feature replication; then
        skip "each node's health is WARNING: $lag_what" "$NEEDS_B"
    elif [ "$partition" -lt 300 ] || [ "$partition" -gt 1500 ]; then
        skip "each node's health is WARNING: $lag_what" "the cut is not 300 to 1,500 s"
    else
        check "east's health is WARNING: $lag_what" wait_until 120 lag_warns east
        check "west's health is WARNING: $lag_what" wait_until 120 lag_warns west
    fi

    run_tests mpos_t03

    section "MPOS-T01: east-west healed, and what west then says of the devices it can't reach"
    # The composite needs east's evidence on west, which cannot cross a cut link,
    # so heal east-west first and keep west's device cut until west has it.
    check "east-west healed; west's device cut kept" heal_nodes
    if has_feature replication; then
        wait_until "$limit" every west composite "Reachable from east only" "${cut_names[@]}"
        check_all "west's composite for each cut device reads \"Reachable from east only\"" \
            west composite "Reachable from east only" "${cut_names[@]}"
    else
        skip "west's composite for the cut devices reads \"Reachable from east only\"" "$NEEDS_B"
    fi
    check "west's device paths healed" heal_west_devices
}

mpos_t03() {
    section "MPOS-T03: the primary unreachable, in the same cut; the peer polls on and refuses metadata edits"
    # West's pulls have failed for the whole cut. It still polls: a new poll comes now.
    check "west kept polling with its last-known inventory" polls_on west
    gated roles "$NEEDS_A" "west refuses an inventory edit, naming the primary" peer_refuses_edit
}

mpos_t02() {
    section "MPOS-T02: connectivity restored; backfill both ways, no duplicate observations"
    local east_c west_c east_snap west_snap east_pulls west_pulls
    if has_feature replication; then
        east_c=$(own_collector east)
        west_c=$(own_collector west)
        east_snap=$(on east "${PROBE[@]}" rows)
        west_snap=$(on west "${PROBE[@]}" rows)
        check "west holds every observation east's collector had made" \
            wait_until "$limit" covers west "$east_snap" "$east_c"
        check "east holds every observation west's collector had made" \
            wait_until "$limit" covers east "$west_snap" "$west_c"
        # A fixed time: two more pulls must store nothing twice, count no gap, and not fail. That
        # they came is a check of its own, because pulls that stopped do nothing wrong either.
        east_pulls=$(pulls_of east)
        west_pulls=$(pulls_of west)
        hold "$quiet" "two more pulls"
        check "west pulled twice more, and has what is new" wait_until "$quiet" pulled_on west "$west_pulls"
        check "east pulled twice more, and has what is new" wait_until "$quiet" pulled_on east "$east_pulls"
        # Oldest first is the seq order of the source's log (test_e13_budget_paces_a_backfill_
        # oldest_first); a packaged node's 50,000-observation pass drains this backfill at once,
        # so here the end state is checked: no error, no gap.
        check "west's backfill of east finished: no pull failed, no gap" replication_clean west "$west_pulls"
        check "east's backfill of west finished: no pull failed, no gap" replication_clean east "$east_pulls"
    else
        skip "west holds every observation east's collector had made" "$NEEDS_B"
        skip "east holds every observation west's collector had made" "$NEEDS_B"
        skip "the backfill finished in both directions, oldest first" "$NEEDS_B"
    fi
    check "east holds no duplicate observation UUIDs" no_duplicates east
    check "west holds no duplicate observation UUIDs" no_duplicates west
}
