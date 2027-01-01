#!/bin/bash
# One group of `make resilience-test`, on a node of its own (Appendix E.36, E.92).
# run.sh starts it, and runs the groups side by side.
#
# Usage: group.sh RUN GROUP SCENARIOS DEB
#   RUN        the run's ID, part of every name
#   GROUP      stops or faults
#   SCENARIOS  comma list of the scenarios to run, in the order of lib.sh
#   DEB        the package under test
# The environment is that of run.sh.
#
#  1. Writes a simulated IOS XE fleet, and starts snmpsim on one address per
#     device (the group's simulator container).
#  2. Boots a systemd ubuntu:26.04 node, installs the package (with S0: the
#     release before it, from GitHub), runs `vakr setup` non-interactively,
#     stores the credentials, applies the inventory (every device at 30 s), and
#     enables vakr-collector, vakr-api, and vakr.target as the setup checklist
#     says.
#  3. Runs the group's scenarios: a self-update to the package while collecting
#     (MVP-ACC-07, update.sh), a service restart, a host reboot; or the telemetry
#     store unavailable and an abrupt power loss. Each checks `vakr check health`
#     and the status views at every stage.
#  4. Accounts for every poll the schedule expected (accounting.py): each is
#     stored, or falls where the collector was not running, or inside the
#     E.8 window of an abrupt stop that recorded a telemetry-loss incident.
#     Anything else is silent loss, and the run fails.
#  5. Runs `vakr acceptance gaps` on the node, through early_gaps.py: the
#     product's own report must explain every gap of the run (MVP-ACC-10, E.44).
set -uo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../../.." || exit 2
RUN=${1:?} GROUP=${2:?} scenarios=${3:?} deb=${4:?}
# shellcheck source=packaging/container/testlib.sh
. packaging/container/testlib.sh
# shellcheck source=tests/system/resilience/lib.sh
. tests/system/resilience/lib.sh
# shellcheck source=tests/system/resilience/update.sh
. tests/system/resilience/update.sh

devices=${RESIL_DEVICES:-8}
outage=${RESIL_OUTAGE:-180}
wants() { [[ ",$scenarios," == *",$1,"* ]]; }
stopped=0

cleanup() {
    local status=$?
    trap '' INT TERM
    if [ "$failures" -gt 0 ] && [ "$stopped" = 0 ]; then collect_logs; fi
    if [ "${RESIL_KEEP:-0}" = 1 ]; then
        echo "resilience: $NODE, $SIM and the network $NETWORK kept (RESIL_KEEP=1)"
    else
        remove_for_good "$status"
        remove_packages
    fi
}
trap cleanup EXIT
trap 'trap "" INT TERM; stopped=1; exit 130' INT
trap 'trap "" INT TERM; stopped=1; exit 143' TERM

section "setup: package, fleet, containers"
mkdir -p "$WORK/wheels"
make_network || { fail "the group gets a network"; exit 1; }
installed_deb=/work/vakr.deb
if wants update; then
    prepare_update "$deb" || exit 2
    installed_deb=/work/from/$FROM_DEB
fi
cp "$deb" "$WORK/vakr.deb"
uv run --quiet python -m tests.system.mpos.simdata "$WORK/fleet" \
    --devices "$devices" --prefix "$NET_PREFIX" --interval 30s || exit 2
while read -r url digest; do
    wheel=$WORK/wheels/${url##*/}
    curl -fsSL -o "$wheel" "$url" && echo "$digest  $wheel" | sha256sum --check --quiet || exit 2
done <"$WORK/fleet/wheels.txt"
mapfile -t ips < <(cut -f2 "$WORK/fleet/devices.tsv")
DEVICE_COUNT=${#ips[@]}
export DEVICE_COUNT

mounts=(--volume "$PWD/$WORK:/work:ro" --volume "$PWD/tests/system/resilience:/acc06:ro")

docker run --detach --name "$SIM" --network "$NETWORK" --ip "$SIM_IP" --cap-add NET_ADMIN \
    "${mounts[@]}" ubuntu:26.04 sleep infinity >/dev/null
endpoints=$(printf -- '--agent-udpv4-endpoint=%s:161 ' "${ips[@]}")
on_sim "export DEBIAN_FRONTEND=noninteractive; $APT_UPDATE && \
    apt-get -qq install -y --no-install-recommends iproute2 >/dev/null && \
    for ip in ${ips[*]}; do ip addr add \$ip/24 dev eth0; done && \
    dpkg-deb -x /work/vakr.deb / && mkdir -p /sim/lib /sim/cache && cp -r /work/fleet/sim/data /sim/ && \
    for w in /work/wheels/*.whl; do $PY -m zipfile -e \$w /sim/lib; done && \
    chown -R nobody:nogroup /sim" ||
    { fail "the simulator container is set up"; exit 1; }
docker exec --detach "$SIM" bash -c "cd /sim && PYTHONPATH=/sim/lib \
    $PY -c 'import sys; from snmpsim.commands.responder import main; sys.exit(main())' \
    --data-dir=/sim/data --cache-dir=/sim/cache $endpoints \
    --process-user=nobody --process-group=nogroup --log-level=error >/sim/snmpsim.log 2>&1"
sim_listening() { [ "$(docker exec "$SIM" ss -Hlun 'sport = :161' | grep -c .)" -ge "$DEVICE_COUNT" ]; }
check "snmpsim listens on all $DEVICE_COUNT device addresses" wait_until 120 sim_listening

# Boot, install, and first-run setup the way docs/operations/install.md describes.
docker run --detach --name "$NODE" --hostname acc06 --privileged --cgroupns=private \
    "${ICMP_RANGE_OPT[@]}" "${NO_KEYS_OPT[@]}" --tmpfs /run --tmpfs /run/lock \
    --network "$NETWORK" --ip "$NODE_IP" "${mounts[@]}" "$IMAGE" >/dev/null
check "the node boots systemd" wait_systemd
check "the package installs (${installed_deb##*/})" on_sh "export DEBIAN_FRONTEND=noninteractive; \
    $APT_UPDATE && cp $installed_deb /tmp/vakr.deb && chmod 0644 /tmp/vakr.deb && \
    apt-get -qq install -y --no-install-recommends /tmp/vakr.deb >/tmp/apt.log 2>&1"
# The password is made here, piped in, and never printed or written to a file.
password="acc06-$(head -c 18 /dev/urandom | base64 | tr -d '/+=')"
check "vakr setup creates the first admin non-interactively (SEC-005)" bash -c \
    "printf '%s\n%s\n' '$password' '$password' | docker exec -i $NODE vakr setup --username acc06-admin"
unset password
check "the credentials are stored 0640 root:vakr" \
    on install -m 0640 -o root -g vakr /work/fleet/credentials.toml /etc/vakr/secrets/credentials.toml
check "vakr credentials check" on vakr credentials check
check "the inventory is applied" on_sh "install -m 0644 /work/fleet/inventory.toml /etc/vakr/inventory.toml \
    && vakr inventory apply"
check "vakr-collector, vakr-api, and vakr.target are enabled and started" \
    on systemctl enable --now vakr-collector.service vakr-api.service vakr.target
[ "$failures" -eq 0 ] || exit 1
check "the first collector run is logged" record_start "install"

section "warm-up: every device polled"
check "all $DEVICE_COUNT devices Active" wait_until 420 all_active
event window_start "$(now_us)" "after warm-up"

# shellcheck source=tests/system/resilience/scenarios.sh
. tests/system/resilience/scenarios.sh
baseline
wants update && scenario_update
wants restart && scenario_restart
wants reboot && scenario_reboot
wants storage && scenario_storage "$outage"
wants power && scenario_power
accounting
gaps_report
finish "resilience-test $GROUP"
