# Helpers for tests/system/mpos/run.sh, the two-position system tests
# (MPOS-T01..T12, blueprint 27.5). Sourced after packaging/container/testlib.sh,
# whose pass/fail/check/finish this file reuses. tests/system/hirdir/run.sh uses it too,
# and sets the names and addresses itself.
#
# Every container and network has the name of its run and group, MPOS_RUN and group, so
# two runs can go on one host and a run removes only what it made:
#   vakr-mpos-<run>-<group>-east, -west   systemd-booted nodes, on both networks
#   vakr-mpos-<run>-<group>-sim           snmpsim answering for every simulated device
#   vakr-mpos-<run>-<group>-inter, -dev   the inter-position and the device network
# shellcheck shell=bash
# shellcheck disable=SC2154  # group, logs, work: from run.sh

PROBE=(/opt/vakr/venv/bin/python /mpos/probe.py)
# systemd takes two kernel keys for each service it starts, and goes on without them where it may
# not. The kernel gives one user 200 by default, and no container starts once they are used up:
# eight booted nodes did that to every project on a host where Docker runs in an unprivileged
# container. vakr uses no keys, so a node here may ask for none.
# shellcheck disable=SC2034  # the two run.sh's
NO_KEYS_OPT=(--security-opt "seccomp=$PWD/tests/system/mpos/no-kernel-keys.json")

set_addresses() {
    # set_addresses INTER DEV: where everything is, from the first three octets of each network.
    INTER_PREFIX=$1 DEV_PREFIX=$2
    EAST_INTER=${INTER_PREFIX}20 WEST_INTER=${INTER_PREFIX}30
    EAST_DEV=${DEV_PREFIX}20 WEST_DEV=${DEV_PREFIX}30
    # shellcheck disable=SC2034  # run.sh's
    SIM_DEV=${DEV_PREFIX}2
    # shellcheck disable=SC2034  # one_side.sh's; below the fleet, whose first device is at .40
    ONE_SIDE_IP=${DEV_PREFIX}39
}
free_network() {
    # free_network NAME: make the network NAME on the first free /24 of the range, and print its
    # first three octets. Docker refuses one that overlaps, so nothing looks first and takes later.
    # The range leaves out the networks of the tests with hirdir (74, 75) and of resilience (86 to 95).
    local third said=""
    for third in {100..163}; do
        said=$(docker network create --subnet "172.29.$third.0/24" "$1" 2>&1) &&
            { echo "172.29.$third."; return 0; }
    done
    echo "mpos: no free network from 172.29.100.0/24 to 172.29.163.0/24: $said" >&2
    return 1
}

section_name="" section_began=$SECONDS
section() {
    # section TITLE: as testlib.sh has it, and how long the section before took.
    [ -z "$section_name" ] || printf 'TIME  %4d s  %s\n' "$((SECONDS - section_began))" "$section_name"
    section_name=$* section_began=$SECONDS
    printf '\n== %s\n' "$*"
}
skip() { printf 'SKIP  %s (%s)\n' "$1" "$2"; }
indent() { while IFS= read -r line; do printf '        %s\n' "$line"; done; }
has_feature() { [[ ",${MPOS_FEATURES:-}," == *",$1,"* ]]; }
gated() {
    # gated FEATURE WHY WHAT CMD...: run the check only when FEATURE is enabled.
    local feature=$1 why=$2 what=$3
    shift 3
    if has_feature "$feature"; then check "$what" "$@"; else skip "$what" "$why"; fi
}

container_of() {
    case $1 in
        east | west | sim) echo "vakr-mpos-${MPOS_RUN:?}-${group:?}-$1" ;;
        *) return 1 ;;
    esac
}
on() {
    # on NODE CMD...: run a command in a container.
    local name
    name=$(container_of "$1") || return 2
    shift
    docker exec "$name" "$@"
}
on_sh() { on "$1" bash -c "$2"; }
on_in() {
    # on_in NODE CMD...: like on, with this shell's stdin passed to the command.
    local name
    name=$(container_of "$1") || return 2
    shift
    docker exec --interactive "$name" "$@"
}

remove_all() {
    local part
    for part in east west sim; do
        docker rm --force "vakr-mpos-${MPOS_RUN:?}-${group:?}-$part" >/dev/null 2>&1
    done
    for part in inter dev; do
        docker network rm "vakr-mpos-${MPOS_RUN:?}-${group:?}-$part" >/dev/null 2>&1
    done
    return 0
}

remove_for_good() {
    # remove_for_good STATUS: remove_all, and after a stop (130 or 143) again for 5 s. Docker
    # still makes the container of a `docker run` that the stop cut off.
    remove_all
    [ "$1" -lt 128 ] || for _ in 1 2 3 4 5; do sleep 1; remove_all; done
}

wait_systemd() {
    local state=""
    for _ in $(seq 90); do
        state=$(on "$1" systemctl is-system-running 2>/dev/null || true)
        case $state in running | degraded) return 0 ;; esac
        sleep 1
    done
    echo "mpos: $1: systemd did not come up (state: ${state:-none})"
    return 1
}

iface_for() {
    # iface_for NODE PREFIX: the interface holding the node's address in that network.
    on_sh "$1" "ip -o -4 addr show | awk '\$4 ~ /^${2//./\\.}/ {print \$2; exit}'"
}

wait_until() {
    # wait_until SECONDS CMD...: retry CMD every 2 s until it succeeds or time runs out. For what
    # must happen. What must NOT happen needs a hold of a fixed time.
    local deadline=$((SECONDS + $1))
    shift
    until "$@" >/dev/null 2>&1; do
        [ "$SECONDS" -lt "$deadline" ] || return 1
        sleep 2
    done
}

hold() {
    # hold SECONDS WHAT: wait, saying so once a minute.
    local left=$1
    echo "mpos: holding $2 for $left s"
    while [ "$left" -gt 0 ]; do
        sleep "$((left < 60 ? left : 60))"
        left=$((left - 60))
        [ "$left" -gt 0 ] && echo "mpos: $2: $left s left"
    done
    return 0
}

run_tests() {
    # run_tests TEST...: each test in turn. One that is not there fails, and is no silent pass.
    local test
    for test in "$@"; do
        if declare -F "$test" >/dev/null; then "$test"; else fail "the test $test is there"; fi
    done
}

# --- what a node reports -------------------------------------------------------

status_of() { on "$1" "${PROBE[@]}" status; }
all_active() {
    # all_active NODE: every simulated device is listed and Active.
    local lines
    lines=$(status_of "$1") || return 1
    [ "$(grep -c . <<<"$lines")" -eq "$DEVICE_COUNT" ] && ! awk -F'\t' '$2 != "active"' <<<"$lines" | grep -q .
}
poll_rows() {
    # poll_rows NODE: obs_poll rows of the node's own collector (its hostname).
    local own
    own=$(on "$1" "${PROBE[@]}" rows) || return 1
    awk -F'\t' '$1 == "obs_poll" {sum += $3} END {print sum + 0}' <<<"$own"
}

port_of() { on east "${PROBE[@]}" port "$1"; }
discovered() {
    # discovered DEVICE...: east knows at least one interface of each; the probe prints None for none.
    local name port
    for name in "$@"; do
        port=$(port_of "$name") && [ -n "$port" ] && [ "$port" != None ] || return 1
    done
}

# --- partitions and delay ------------------------------------------------------

nft_drop() {
    # nft_drop NODE TABLE ADDR...: drop every packet arriving from these addresses.
    # Only the input hook: requests still leave and nothing comes back, so the
    # collector sees timeouts, as across a real partition. Dropping in the output
    # hook makes sends fail locally, which vakr rightly reports as its own
    # collector degraded (OBS-003) for every device, not as the cut ones down.
    local node=$1 table=$2
    shift 2
    local set
    set=$(IFS=,; echo "$*")
    on_sh "$node" "nft add table inet $table && \
        nft 'add chain inet $table in { type filter hook input priority 0; policy accept; }' && \
        nft add rule inet $table in ip saddr '{ $set }' drop"
}
nft_clear() { on_sh "$1" "nft delete table inet $2 2>/dev/null || true"; }

cut_nodes() {
    nft_drop east mpos_nodes "$WEST_INTER" "$WEST_DEV" && nft_drop west mpos_nodes "$EAST_INTER" "$EAST_DEV"
}
heal_nodes() { nft_clear east mpos_nodes && nft_clear west mpos_nodes; }
cut_west_devices() { nft_drop west mpos_devices "${CUT_IPS[@]}"; }
heal_west_devices() { nft_clear west mpos_devices; }

delay() {
    # delay NODE PREFIX MS: netem delay on the node's interface in that network.
    local dev
    dev=$(iface_for "$1" "$2") && [ -n "$dev" ] || return 1
    on "$1" tc qdisc replace dev "$dev" root netem delay "${3}ms"
}

# --- roles and replication (M5 parts A and B) ----------------------------------

configure_roles() {
    # The contract part A builds to (ADR-024): east is the metadata primary and
    # west the peer; each node pulls the other with a replication token that the
    # node it pulls from issued, kept in /etc/vakr/secrets/replication.token.
    # Each node's vakr-api is reached over HTTPS on port 443 through tlsproxy.py,
    # a test-only TLS terminator whose test CA each node trusts in
    # /etc/vakr/tls/ca.d (docs/operations/two-positions.md; nothing weakens TLS).
    # configure_roles [NAME...]: the CA signs a certificate for each NAME too.
    tls_terminators "$@" || return 1
    # east pulls west's observations from node.peer_url, west east's from its primary_url (MPOS-004).
    printf '[node]\nrole = "primary"\nposition = "east"\npeer_url = "https://%s"\n' "$WEST_INTER" \
        >"$work/east-role.toml"
    printf '[node]\nrole = "peer"\nposition = "west"\nprimary_url = "https://%s"\n' "$EAST_INTER" \
        >"$work/west-role.toml"
    on east install -D -m 0644 /work/east-role.toml /etc/vakr/conf.d/50-mpos-role.toml &&
        on west install -D -m 0644 /work/west-role.toml /etc/vakr/conf.d/50-mpos-role.toml || return 1
    issue_token east west && issue_token west east
}
tls_terminators() {
    # A test CA and one server certificate per position (SAN = its inter-node
    # address), made on the host into /work/tls, then a TLS terminator on :443
    # in each node in front of vakr-api on 127.0.0.1:8080.
    uv run --quiet python tests/system/mpos/tlsproxy.py gen "$work/tls" \
        "$EAST_INTER" "$WEST_INTER" "$@" || return 1
    local node addr
    for node in east west; do
        addr=$EAST_INTER
        [ "$node" = west ] && addr=$WEST_INTER
        on "$node" install -D -m 0644 /work/tls/mpos-test-ca.pem /etc/vakr/tls/ca.d/mpos-test.pem &&
            tls_terminator "$node" "$addr" || return 1
    done
}
tls_terminator() {
    # tls_terminator NODE ADDRESS: start it. A reboot of the node takes it away.
    on "$1" systemd-run --unit mpos-tls --property=Restart=always \
        /opt/vakr/venv/bin/python3 /mpos/tlsproxy.py serve "/work/tls/$2.pem" "/work/tls/$2.key" \
        "$2" 443 8080 >/dev/null
}
issue_token() {
    # issue_token ISSUER HOLDER: a token from ISSUER, installed on HOLDER, never printed.
    local token
    token=$(on "$1" vakr replication token create "mpos-$2" | grep -o 'vkr_[A-Za-z0-9_-]*' | head -1)
    [ -n "$token" ] || return 1
    printf '%s\n' "$token" |
        on_in "$2" install -m 0640 -o root -g vakr /dev/stdin /etc/vakr/secrets/replication.token
}

# --- failure logs --------------------------------------------------------------

collect_logs() {
    mkdir -p "$logs"
    for node in east west; do
        on "$node" journalctl -b --no-pager >"$logs/$node-journal.txt" 2>&1
        on "$node" vakr status --json >"$logs/$node-status.json" 2>&1
        on "$node" "${PROBE[@]}" rows >"$logs/$node-rows.tsv" 2>&1
        on "$node" nft list ruleset >"$logs/$node-nft.txt" 2>&1
    done
    on sim cat /sim/snmpsim.log >"$logs/sim-snmpsim.log" 2>&1
    echo "mpos: logs in $logs"
}
