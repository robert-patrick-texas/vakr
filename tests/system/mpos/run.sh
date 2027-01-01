#!/bin/bash
# One group of the two-position system tests, `run.sh GROUP` (blueprint 27.5, Appendix E.91).
# tests/system/mpos/groups.sh starts it, several side by side, and says what each group is.
# It sets MPOS_RUN, MPOS_SIZE and MPOS_FEATURES, and puts the packages in dist/mpos-test/<run>/work.
#
#  1. Writes a simulated IOS XE fleet, and starts snmpsim on one address per device.
#  2. Boots two systemd ubuntu:26.04 nodes, east and west, on an inter-position
#     network and a device network; installs the package; applies the same
#     inventory; starts vakr-collector and vakr-api.
#  3. Adds 30 ms netem each way between the nodes (60 ms RTT) and 60 ms on
#     west's path to the devices, waits until both nodes show every device Active,
#     and runs the group's tests.
#
# Checks that need node roles or replication run only when MPOS_FEATURES names
# them, and print SKIP with the reason otherwise. See docs/development/two-position-tests.md.
set -uo pipefail
exec 3>&1  # what a check must show although check() discards its output goes through fd 3

cd "$(dirname "${BASH_SOURCE[0]}")/../../.." || exit 2
# shellcheck source=packaging/container/testlib.sh
. packaging/container/testlib.sh
# shellcheck source=tests/system/mpos/lib.sh
. tests/system/mpos/lib.sh

group=${1:?a group: tests/system/mpos/groups.sh names them}
work=dist/mpos-test/${MPOS_RUN:?}/work/$group
logs=dist/mpos-test/$MPOS_RUN/$group
image=vakr-systemd-test:run-$MPOS_RUN

# The full fleet is 100 devices (the Architect, 2026-12-11), and the release's cut 330 s with 30 s
# polls: as large a backlog as 600 s with 60 s polls, which the night keeps (2027-01-01).
interval=30s devices=8 partition=330
case $group-$MPOS_SIZE in
    cut-night) interval=60s devices=100 partition=600 ;;
    cut-release) devices=100 ;;
    cut-quick) partition=120 ;;
esac
partition=${MPOS_PARTITION_SECONDS:-$partition}
devices=${MPOS_DEVICES:-$devices}
# shellcheck disable=SC2034  # the tests use both
# What must NOT happen gets a fixed time, two polls of each device and a bit; an event that must
# come gets a wait of at most the limit.
quiet=$((${interval%s} * 2 + 10)) limit=300

cleanup() {
    local status=$?
    trap '' INT TERM # a second signal must not cut this short
    if [ "$failures" -gt 0 ]; then collect_logs; fi
    [ "${MPOS_KEEP:-0}" = 1 ] || remove_for_good "$status"
}

section "setup: fleet, containers"
mkdir -p "$work/wheels"
trap cleanup EXIT
trap 'trap "" INT TERM; exit 130' INT
trap 'trap "" INT TERM; exit 143' TERM
inter=$(free_network "vakr-mpos-$MPOS_RUN-$group-inter" 172.29 100 163) || exit 2
dev=$(free_network "vakr-mpos-$MPOS_RUN-$group-dev" 172.29 100 163) || exit 2
set_addresses "$inter" "$dev"
ln "$work/../vakr.deb" "$work/vakr.deb" || exit 2
case $group in # what both nodes install first
    update-*) ln "$work/../old.deb" "$work/node.deb" || exit 2 ;;
    *) ln "$work/../vakr.deb" "$work/node.deb" || exit 2 ;;
esac
uv run --quiet python -m tests.system.mpos.simdata "$work/fleet" \
    --devices "$devices" --prefix "$DEV_PREFIX" --interval "$interval" || exit 2
while read -r url digest; do
    wheel=$work/wheels/${url##*/}
    curl -fsSL -o "$wheel" "$url" && echo "$digest  $wheel" | sha256sum --check --quiet || exit 2
done <"$work/fleet/wheels.txt"
mapfile -t names < <(cut -f1 "$work/fleet/devices.tsv")
mapfile -t ips < <(cut -f2 "$work/fleet/devices.tsv")
DEVICE_COUNT=${#names[@]}
half=$((DEVICE_COUNT / 2))
CUT_IPS=("${ips[@]:0:half}")
# shellcheck disable=SC2034  # phases.sh's
cut_names=("${names[@]:0:half}")
# shellcheck disable=SC2034  # phases.sh's
kept_names=("${names[@]:half}")
export DEVICE_COUNT
mounts=(--volume "$PWD/$work:/work:ro" --volume "$PWD/tests/system/mpos:/mpos:ro")
sim_ips=("${ips[@]}" "$ONE_SIDE_IP") # the device of MPOS-T07, T11 and T12 is no part of the fleet

start_sim() {
    # One responder answers for 100 devices each 30 s from two nodes: it takes a fifth of a CPU.
    local endpoints
    endpoints=$(printf -- '--agent-udpv4-endpoint=%s:161 ' "${sim_ips[@]}")
    docker run --detach --name "$(container_of sim)" --privileged --network "vakr-mpos-$MPOS_RUN-$group-dev" \
        --ip "$SIM_DEV" "${mounts[@]}" ubuntu:26.04 sleep infinity >/dev/null &&
        on_sh sim "export DEBIAN_FRONTEND=noninteractive; $APT_UPDATE && \
            apt-get -qq install -y --no-install-recommends iproute2 >/dev/null && \
            for ip in ${sim_ips[*]}; do ip addr add \$ip/24 dev eth0; done && \
            dpkg-deb -x /work/vakr.deb / && mkdir -p /sim/lib /sim/cache && cp -r /work/fleet/sim/data /sim/ && \
            for w in /work/wheels/*.whl; do /opt/vakr/venv/bin/python -m zipfile -e \$w /sim/lib; done && \
            chown -R nobody:nogroup /sim" &&
        docker exec --detach "$(container_of sim)" bash -c "cd /sim && PYTHONPATH=/sim/lib \
            /opt/vakr/venv/bin/python -c 'import sys; from snmpsim.commands.responder import main; sys.exit(main())' \
            --data-dir=/sim/data --cache-dir=/sim/cache $endpoints \
            --process-user=nobody --process-group=nogroup --log-level=error >/sim/snmpsim.log 2>&1"
}
start_node() {
    local node=$1 inter=$2 dev=$3 name
    name=$(container_of "$node")
    printf '[node]\nposition = "%s"\n' "$node" >"$work/$node-position.toml"
    docker run --detach --name "$name" --hostname "$node" --privileged --cgroupns=private \
        "${ICMP_RANGE_OPT[@]}" "${NO_KEYS_OPT[@]}" --tmpfs /run --tmpfs /run/lock \
        --network "vakr-mpos-$MPOS_RUN-$group-inter" --ip "$inter" "${mounts[@]}" "$image" >/dev/null &&
        docker network connect --ip "$dev" "vakr-mpos-$MPOS_RUN-$group-dev" "$name" && wait_systemd "$node" &&
        on_sh "$node" "export DEBIAN_FRONTEND=noninteractive; $APT_UPDATE && \
            cp /work/node.deb /tmp/ && chmod 0644 /tmp/node.deb && \
            apt-get -qq install -y --no-install-recommends nftables iproute2 /tmp/node.deb >/tmp/apt.log 2>&1" &&
        on "$node" install -D -m 0644 "/work/$node-position.toml" /etc/vakr/conf.d/40-mpos-position.toml &&
        on "$node" install -m 0640 -o root -g vakr /work/fleet/credentials.toml \
            /etc/vakr/secrets/credentials.toml &&
        on "$node" install -m 0644 /work/fleet/inventory.toml /etc/vakr/inventory.toml &&
        # With roles, west is a peer: it starts empty and copies east's inventory.
        if has_feature roles && [ "$node" = west ]; then return 0; fi &&
        on "$node" vakr inventory apply >/dev/null
}
start_sim & sim=$!
start_node east "$EAST_INTER" "$EAST_DEV" & east=$!
start_node west "$WEST_INTER" "$WEST_DEV" & west=$!
wait "$sim" || fail "the simulator container is set up"
# The collectors back discovery off after a failure (60 s, doubling), so snmpsim
# must listen on every address before they start.
sim_listening() { [ "$(on sim ss -Hlun 'sport = :161' | grep -c .)" -ge "${#sim_ips[@]}" ]; }
check "snmpsim listens on all ${#sim_ips[@]} device addresses" wait_until 120 sim_listening
wait "$east"
check "east: package installed and the fleet applied" test $? -eq 0
wait "$west"
check "west: package installed and the fleet applied" test $? -eq 0
[ "$failures" -eq 0 ] || exit 1
if has_feature roles; then check "roles: east primary, west peer, tokens exchanged" configure_roles
else skip "node roles and replication tokens" "needs node roles"; fi
for node in east west; do
    check "$node: vakr-collector and vakr-api start" \
        on "$node" systemctl enable --now vakr-api.service vakr-collector.service vakr.target
done
inter_delays() { delay east "$INTER_PREFIX" 30 && delay west "$INTER_PREFIX" 30; }
check "60 ms RTT between the positions (netem 30 ms each way)" inter_delays
check "west's path to the devices delayed 60 ms" delay west "$DEV_PREFIX" 60
[ "$failures" -eq 0 ] || exit 1

section "warm-up: both nodes poll every device"
for node in east west; do
    check "$node shows all $DEVICE_COUNT devices Active" wait_until 600 all_active "$node"
done

for part in phases one_side check retire add promote update; do
    # shellcheck source=/dev/null  # shellcheck reads each of these files alone
    . "tests/system/mpos/$part.sh" || exit 2
done
case $group in
    cut) run_tests mpos_t04 mpos_t01 mpos_t02 ;; # mpos_t01 runs mpos_t03
    side) run_tests mpos_t07 mpos_t05 ;;
    retire) run_tests mpos_t11 ;;
    add) run_tests mpos_t12_first mpos_t08 mpos_t12_second ;;
    update-*) run_tests mpos_t06 ;;
    *) fail "the group $group is known" ;;
esac
finish "mpos-test $group"
