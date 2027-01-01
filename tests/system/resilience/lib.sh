# Helpers for the resilience system tests (MVP-ACC-06, blueprint 27.6, Appendix
# E.36). run.sh sources it for the groups and their scenarios; group.sh sources it
# after packaging/container/testlib.sh, whose pass/fail/check/section/finish this
# file reuses, with RUN and GROUP set.
#
# Every name is of the run and the group, so two runs can go on one host:
#   vakr-acc06-<run>-<group>-node   the systemd-booted vakr node (vakr-collector, vakr-api)
#   vakr-acc06-<run>-<group>-sim    snmpsim answering for every simulated device
#   vakr-acc06-<run>-<group>-net    the device network, the first free /24 of
#                                   172.29.86.0 to 172.29.95.0
#   dist/resilience-test/run-<run>/<group>/   the group's files, mounted as /work
# shellcheck shell=bash

# shellcheck disable=SC2034  # these are group.sh's and scenarios.sh's too
NET_BASE=${RESIL_NET_BASE:-172.29.}
NODE=vakr-acc06-${RUN-}-${GROUP-}-node
SIM=vakr-acc06-${RUN-}-${GROUP-}-sim
NETWORK=vakr-acc06-${RUN-}-${GROUP-}-net
IMAGE=vakr-systemd-test:run-${RUN-}
PY=/opt/vakr/venv/bin/python
WORK=dist/resilience-test/run-${RUN-}/${GROUP-}
EVENTS=$WORK/events.tsv

# --- the groups (Appendix E.92) ---------------------------------------------------

# The scenarios of each group, in the order they run. Each group needs a node of its own:
# after a power loss the health check warns of it for 24 hours, and the node of an update
# starts on the release before.
declare -A GROUP_SCENARIOS=([stops]="update restart reboot" [faults]="storage power")

known_scenarios() {
    # known_scenarios LIST: the comma list names scenarios, and nothing else. A name with a
    # mistake must not pass as a run that tested nothing.
    local name
    [[ "$1" == *[a-z]* ]] || { echo "resilience: RESIL_SCENARIOS names no scenario"; return 1; }
    for name in ${1//,/ }; do
        [[ " ${GROUP_SCENARIOS[*]} " == *" $name "* ]] ||
            { echo "resilience: no scenario is named '$name' (a comma goes between the names:" \
                "${GROUP_SCENARIOS[*]})"; return 1; }
    done
}
scenarios_of() {
    # scenarios_of GROUP LIST: print the group's scenarios that the comma list names.
    local name chosen=()
    for name in ${GROUP_SCENARIOS[$1]}; do
        if [[ ",$2," == *",$name,"* ]]; then chosen+=("$name"); fi
    done
    local IFS=,
    echo "${chosen[*]}"
}

# --- small helpers -----------------------------------------------------------------

skip() { printf 'SKIP  %s (%s)\n' "$1" "$2"; }
note() { printf '      %s\n' "$*"; }
indent() { while IFS= read -r line; do printf '        %s\n' "$line"; done; }
now_us() {
    # now_us: epoch microseconds from bash's own clock. Not `date +%s%6N`: uutils date
    # (Ubuntu 26.04) drops the leading zeros of %N before it cuts six digits, so in the
    # first 0.1 s of each second it read up to 0.98 s late (E.36 decision 8). The locale
    # may write the decimal point as a comma, so drop whichever character it is.
    echo "${EPOCHREALTIME/[!0-9]/}"
}

on() { docker exec "$NODE" "$@"; }
on_sh() { docker exec "$NODE" bash -c "$1"; }
on_sim() { docker exec "$SIM" bash -c "$1"; }
probe() { docker exec "$NODE" "$PY" /acc06/probe.py "$@"; }
# The telemetry and spool reads run as vakr, so nothing they open becomes root's.
probe_vakr() { docker exec "$NODE" runuser -u vakr -- "$PY" /acc06/probe.py "$@"; }

make_network() {
    # make_network: create the group's network on the first free /24, and set NET_PREFIX,
    # NODE_IP and SIM_IP. Docker itself refuses a subnet that another network has, so two
    # runs that start together never share one: nothing looks first and takes it later.
    local third said=""
    for third in {86..95}; do
        NET_PREFIX=$NET_BASE$third.
        NODE_IP=${NET_PREFIX}20 SIM_IP=${NET_PREFIX}2
        said=$(docker network create --subnet "${NET_PREFIX}0/24" "$NETWORK" 2>&1) && return 0
    done
    echo "resilience: none of ${NET_BASE}86.0/24 to ${NET_BASE}95.0/24 is free: $said"
    return 1
}

remove_all() {
    # remove_all: remove this group's containers and network, and nothing else. A command
    # that was stopped can leave a container that docker still starts: the network then
    # stays in use, so try again.
    for _ in 1 2 3 4 5; do
        docker rm --force "vakr-acc06-${RUN:?}-${GROUP:?}-node" "vakr-acc06-${RUN:?}-${GROUP:?}-sim" \
            >/dev/null 2>&1
        docker network rm "vakr-acc06-${RUN:?}-${GROUP:?}-net" >/dev/null 2>&1
        docker network inspect "$NETWORK" >/dev/null 2>&1 || return 0
        sleep 1
    done
    echo "resilience: $NETWORK is still there; remove it by name"
}

remove_packages() {
    # remove_packages: remove the copies of packages and wheels. The logs and the evidence stay.
    rm -rf "dist/resilience-test/run-${RUN:?}/${GROUP:?}/from" \
        "dist/resilience-test/run-${RUN:?}/${GROUP:?}/candidate" \
        "dist/resilience-test/run-${RUN:?}/${GROUP:?}/wheels" \
        "dist/resilience-test/run-${RUN:?}/${GROUP:?}/vakr.deb"
}

running() { [ "$(docker inspect -f '{{.State.Running}}' "$NODE" 2>/dev/null)" = true ]; }

wait_systemd() {
    local state=""
    for _ in $(seq 120); do
        state=$(on systemctl is-system-running 2>/dev/null || true)
        case $state in running | degraded) return 0 ;; esac
        sleep 1
    done
    echo "resilience: systemd did not come up (state: ${state:-none})"
    return 1
}

wait_until() {
    # wait_until SECONDS CMD...: retry CMD every 5 s until it succeeds or time runs out.
    local deadline=$((SECONDS + $1))
    shift
    until "$@" >/dev/null 2>&1; do
        [ "$SECONDS" -lt "$deadline" ] || return 1
        sleep 5
    done
}

hold() {
    # hold SECONDS WHAT: wait, saying so once a minute.
    local left=$1
    echo "resilience: holding $2 for $left s"
    while [ "$left" -gt 0 ]; do
        sleep "$((left < 60 ? left : 60))"
        left=$((left - 60))
        [ "$left" -gt 0 ] && echo "resilience: $2: $left s left"
    done
    return 0
}

# --- the run log the accounting reads (accounting.py) ---------------------------

event() {
    # event KIND ARGS...: append one tab-separated line to the run log.
    local IFS=$'\t'
    echo "$*" >>"$EVENTS"
}
collector_up() { [ "$(on systemctl is-active vakr-collector.service 2>/dev/null)" = active ]; }
api_up() { [ "$(on systemctl is-active vakr-api.service 2>/dev/null)" = active ]; }
invocation() { on systemctl show --property InvocationID --value vakr-collector.service 2>/dev/null; }
record_start() {
    # record_start LABEL [OLD_INVOCATION]: wait for a new collector run, then log when it
    # became ready (READY=1, systemd's ActiveEnterTimestamp) as a run start.
    local label=$1 old=${2:-} started
    wait_until 180 collector_up || return 1
    if [ -n "$old" ]; then
        wait_until 60 bash -c "[ \"\$(docker exec $NODE systemctl show -P InvocationID \
            vakr-collector.service)\" != '$old' ]" || return 1
    fi
    started=$(probe started) || return 1
    event run_start "$started" "$label"
}
record_end() { event run_end "$(now_us)" "$1" "$2"; }

# --- what the node reports -----------------------------------------------------

status_lines() { probe status; }
all_active() {
    # all_active: every simulated device is listed and Active.
    local lines
    lines=$(status_lines) || return 1
    [ "$(grep -c . <<<"$lines")" -eq "$DEVICE_COUNT" ] && ! awk -F'\t' '$2 != "active"' <<<"$lines" | grep -q .
}
none_down() {
    # none_down: no device, and no position of a device, is labelled Down (invariant 2).
    local lines
    lines=$(status_lines) || return 1
    [ -n "$lines" ] && ! grep -qi 'down' <<<"$lines"
}
all_unknown_not_down() {
    # all_unknown_not_down: every device reads "Unknown — ..." (E.2 row 3), none Down.
    local lines
    lines=$(status_lines) || return 1
    none_down && ! awk -F'\t' '$3 !~ /^Unknown/' <<<"$lines" | grep -q .
}
all_name_refusal() {
    # all_name_refusal: every device reads "Unknown — telemetry refusing writes" (E.50).
    local lines
    lines=$(status_lines) || return 1
    [ -n "$lines" ] && ! awk -F'\t' '$3 !~ /refusing writes$/' <<<"$lines" | grep -q .
}
# Both commands exit 1 on WARNING, which is an answer, not a failure: their output is
# captured whatever the status, because group.sh's pipefail would fail any pipe from them.
health_line() { on vakr check health 2>/dev/null || true; }
check_part() {
    # check_part NAME: that check's line of `vakr doctor`, "[STATUS  ] name: summary". The
    # single Nagios line of `vakr check health` cannot be split: summaries contain ';'.
    local all
    all=$(on vakr doctor 2>/dev/null || true)
    grep -m 1 -E "^\[[A-Z]+ *\] $1: " <<<"$all"
}
health_status() { on vakr check health >/dev/null 2>&1; echo $?; }
spool_says() {
    # spool_says TEXT: the Nagios line of `vakr check health` and the spool check say TEXT.
    local line part
    line=$(health_line)
    part=$(check_part spool) || return 1
    grep -qF -- "$1" <<<"$line" && grep -qF -- "$1" <<<"$part"
}
spool_quiet() {
    # spool_quiet: the spool check is at most a recent-incident warning, nothing waits long.
    local part
    part=$(check_part spool) || return 1
    ! grep -qE 'not accepting writes|ingestion behind|CRITICAL|exhausted' <<<"$part"
}

# --- failure logs --------------------------------------------------------------

collect_logs() {
    local dir=$WORK/logs
    mkdir -p "$dir"
    if running; then
        on journalctl -b --no-pager >"$dir/node-journal.txt" 2>&1
        on vakr status --json >"$dir/node-status.json" 2>&1
        on vakr check health >"$dir/node-health.txt" 2>&1
        probe_vakr incidents >"$dir/node-incidents.jsonl" 2>&1
    fi
    docker logs "$SIM" >"$dir/sim.log" 2>&1
    echo "resilience: logs in $dir"
}
