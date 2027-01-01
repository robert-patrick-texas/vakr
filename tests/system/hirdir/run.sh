#!/bin/bash
# `make hirdir-test`: vakr with the real hirdir, CFG-025 (blueprint E.43, ADR-037).
# Opt-in, never part of `make check`. Needs docker with privileged containers, uv,
# curl, and outbound HTTPS (the Ubuntu archive, PyPI for snmpsim).
#
#  1. Boots a pair of vakr nodes that poll three devices of their own file.
#  2. Boots hirdir from its package, behind nginx with TLS under a prefix, and fills it.
#  3. Joins the two, and changes hirdir's inventory as people would (phases.sh).
#
# Environment:
#   HIRDIR_DEB   hirdir's package (required)
#   DEB          an already-built package of vakr (default: build one)
#   HIRDIR_KEEP  1 keeps the containers and the run's image tag, for debugging
# See docs/development/hirdir-tests.md.
set -uo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../../.." || exit 2
# shellcheck source=packaging/container/testlib.sh
. packaging/container/testlib.sh
# shellcheck source=tests/system/mpos/lib.sh
. tests/system/mpos/lib.sh
# shellcheck source=tests/system/mpos/promote.sh
. tests/system/mpos/promote.sh
# shellcheck source=tests/system/hirdir/lib.sh
. tests/system/hirdir/lib.sh

run=$$
work=dist/hirdir-test/$run/work
logs=dist/hirdir-test/$run
image=vakr-systemd-test:run-$run  # a tag of its own, as the two-position harness has
exec 3>&1

cleanup() {
    local status=$?
    trap '' INT TERM # a second signal must not cut this short
    if [ "$failures" -gt 0 ]; then collect_logs; fi
    if [ "${HIRDIR_KEEP:-0}" = 1 ]; then
        echo "hirdir-test: kept (HIRDIR_KEEP=1): the containers and networks vakr-hirdir-$run-*," \
            "the image $image, and $work"
    else
        remove_for_good "$status"
        docker image rm "vakr-systemd-test:run-${run:?}" >/dev/null 2>&1 || true
        rm -rf "dist/hirdir-test/${run:?}/work"
    fi
}

section "setup: packages, fleet, containers"
[ -f "${HIRDIR_DEB:-}" ] || { echo "hirdir-test: HIRDIR_DEB names no package of hirdir"; exit 2; }
mkdir -p "$work/wheels"
trap cleanup EXIT
trap 'trap "" INT TERM; exit 130' INT
trap 'trap "" INT TERM; exit 143' TERM
deb=${DEB:-}
if [ -z "$deb" ]; then
    packaging/build-deb.sh "$work" || exit 2
    deb=$(find "$work" -maxdepth 1 -name 'vakr_*_amd64.deb' | sort | tail -1)
fi
[ -f "$deb" ] || { echo "hirdir-test: no package at '${deb}'"; exit 2; }
cp "$deb" "$work/vakr.deb" && cp "$HIRDIR_DEB" "$work/hirdir.deb" || exit 2
inter=$(free_network "vakr-hirdir-$run-inter" 172.29 74 85) || exit 2
dev=$(free_network "vakr-hirdir-$run-dev" 172.29 74 85) || exit 2
set_addresses "$inter" "$dev"
HIRDIR_IP=${INTER_PREFIX}10
uv run --quiet python -m tests.system.hirdir.fleet "$work/fleet" "$DEV_PREFIX" || exit 2
while read -r url digest; do
    wheel=$work/wheels/${url##*/}
    curl -fsSL -o "$wheel" "$url" && echo "$digest  $wheel" | sha256sum --check --quiet || exit 2
done <"$work/fleet/wheels.txt"
mapfile -t ips <"$work/fleet/addresses.txt"

docker build --quiet --tag vakr-systemd-test --tag "$image" - \
    <packaging/container/Dockerfile.systemd >/dev/null || exit 2
mounts=(--volume "$PWD/$work:/work:ro" --volume "$PWD/tests/system/mpos:/mpos:ro"
    --volume "$PWD/tests/system/hirdir:/lab:ro")

docker run --detach --name "$(container_of sim)" --privileged \
    --network "vakr-hirdir-$run-dev" --ip "$SIM_DEV" "${mounts[@]}" ubuntu:26.04 sleep infinity >/dev/null
endpoints=$(printf -- '--agent-udpv4-endpoint=%s:161 ' "${ips[@]}")
on_sh sim "export DEBIAN_FRONTEND=noninteractive; $APT_UPDATE && \
    apt-get -qq install -y --no-install-recommends iproute2 >/dev/null && \
    for ip in ${ips[*]}; do ip addr add \$ip/24 dev eth0; done && \
    dpkg-deb -x /work/vakr.deb / && mkdir -p /sim/lib /sim/cache && cp -r /work/fleet/sim/data /sim/ && \
    for w in /work/wheels/*.whl; do /opt/vakr/venv/bin/python -m zipfile -e \$w /sim/lib; done && \
    chown -R nobody:nogroup /sim" ||
    { fail "the simulator container is set up"; exit 1; }
# The plain SNMPv2c responder looks for the file of an address; the other one knows communities alone.
docker exec --detach "$(container_of sim)" bash -c "cd /sim && PYTHONPATH=/sim/lib \
    /opt/vakr/venv/bin/python -c 'import sys; from snmpsim.commands.responder_lite import main; sys.exit(main())' \
    --data-dir=/sim/data --cache-dir=/sim/cache $endpoints \
    --process-user=nobody --process-group=nogroup --log-level=error >/sim/snmpsim.log 2>&1"
sim_listening() { [ "$(on sim ss -Hlun 'sport = :161' | grep -c .)" -ge "${#ips[@]}" ]; }
check "snmpsim listens on all ${#ips[@]} device addresses" wait_until 120 sim_listening

boot() {
    # boot NAME IP PACKAGES: a systemd container on the inter-node network, with packages.
    local name
    name=$(container_of "$1")
    docker run --detach --name "$name" --hostname "$1" --privileged --cgroupns=private \
        "${ICMP_RANGE_OPT[@]}" "${NO_KEYS_OPT[@]}" --tmpfs /run --tmpfs /run/lock \
        --network "vakr-hirdir-$run-inter" --ip "$2" --add-host "$HIRDIR_NAME:$HIRDIR_IP" \
        "${mounts[@]}" "$image" >/dev/null &&
        wait_systemd "$1" &&
        on_sh "$1" "export DEBIAN_FRONTEND=noninteractive; $APT_UPDATE && \
            cp /work/vakr.deb /work/hirdir.deb /tmp/ && chmod 0644 /tmp/*.deb && \
            apt-get -qq install -y --no-install-recommends $3 >/tmp/apt.log 2>&1"
}
start_node() {
    boot "$1" "$2" "nftables iproute2 /tmp/vakr.deb" &&
        docker network connect --ip "$3" "vakr-hirdir-$run-dev" "$(container_of "$1")" &&
        on_in "$1" install -D -m 0644 /dev/stdin /etc/vakr/conf.d/40-lab.toml \
            <<<$'config_version = 5\n[polling]\ndefault_interval = "30s"' &&
        on "$1" install -m 0640 -o root -g vakr /work/fleet/credentials.toml \
            /etc/vakr/secrets/credentials.toml
}
check "east: package installed" start_node east "$EAST_INTER" "$EAST_DEV"
check "west: package installed" start_node west "$WEST_INTER" "$WEST_DEV"
on east install -m 0644 /work/fleet/inventory.toml /etc/vakr/inventory.toml
check "east holds its own three devices" on east vakr inventory apply
check "east primary, west peer, tokens exchanged" configure_roles "$HIRDIR_NAME"
for name in east west; do
    check "$name: vakr-collector and vakr-api start" \
        on "$name" systemctl enable --now vakr-api.service vakr-collector.service vakr.target
done

start_hirdir() {
    boot hirdir "$HIRDIR_IP" "nginx /tmp/hirdir.deb" &&
        on_sh hirdir "install -m 0600 /work/tls/$HIRDIR_NAME.key /etc/ssl/private/lab.key &&
            install -m 0644 /work/tls/$HIRDIR_NAME.pem /etc/ssl/certs/lab.pem &&
            printf 'server {\n    listen 443 ssl;\n    server_name $HIRDIR_NAME;\n    ssl_certificate /etc/ssl/certs/lab.pem;\n    ssl_certificate_key /etc/ssl/private/lab.key;\n}\n' \
                >/etc/nginx/sites-available/lab && ln -s ../sites-available/lab /etc/nginx/sites-enabled/ &&
            nginx -t -q && systemctl restart nginx &&
            hirdir-setup --site /etc/nginx/sites-available/lab --prefix /inventory --yes" >&2 &&
        on_sh hirdir "umask 077; hirdir admin create-user --role admin --name 'Ada Example' ada |
            sed -n 's/^access code: //p' >/root/lab-access-code; test -s /root/lab-access-code"
}
check "hirdir: its package installed, behind nginx at $HIRDIR_URL" start_hirdir
check "hirdir answers" wait_until 60 hirdir seen
[ "$failures" -eq 0 ] || exit 1

# The two tokens go from hirdir into the nodes' credentials files, and are shown nowhere.
tokens=$(hirdir seed "$DEV_PREFIX")
check "hirdir holds the lab's inventory, and made two tokens" equals "$(grep -c '^hirdir' <<<"$tokens")" 2
[ "$failures" -eq 0 ] || exit 1
for name in east west; do
    printf '%s\n' "$tokens" | on_in "$name" tee -a /etc/vakr/secrets/credentials.toml >/dev/null
done

# shellcheck source=tests/system/hirdir/phases.sh
. tests/system/hirdir/phases.sh
joining
polling_on
reporting
hardware_seen
model_known
watching_by_ping
by_the_timer
replacing
clearing
many_stops
hirdir_stops
losing_the_primary
leaving
no_token_leaked
finish hirdir-test
