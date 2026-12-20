# Helpers for tests/system/hirdir/run.sh, the system test of vakr with hirdir
# (CFG-025, blueprint E.43). Sourced after tests/system/mpos/lib.sh, whose node
# helpers it uses: east is the primary and west the peer, as there. Only the names
# and the networks differ, and hirdir is one container more.
#
#   vakr-hirdir-east, vakr-hirdir-west  systemd-booted vakr nodes
#   vakr-hirdir-hirdir                  hirdir behind nginx, at hirdir.example.net
#   vakr-hirdir-sim                     snmpsim answering for every simulated device
#   vakr-hirdir-inter, vakr-hirdir-dev  172.29.74.0/24 and 172.29.75.0/24
# shellcheck shell=bash
# shellcheck disable=SC2034,SC2154  # mpos/lib.sh, run.sh and phases.sh use these; work: from run.sh

INTER_PREFIX=172.29.74.
DEV_PREFIX=172.29.75.
EAST_INTER=${INTER_PREFIX}20
WEST_INTER=${INTER_PREFIX}30
EAST_DEV=${DEV_PREFIX}20
WEST_DEV=${DEV_PREFIX}30
SIM_DEV=${DEV_PREFIX}2
HIRDIR_IP=${INTER_PREFIX}10
HIRDIR_NAME=hirdir.example.net
HIRDIR_URL=https://$HIRDIR_NAME/inventory
HIRDIR_PY=/opt/hirdir/venv/bin/python
UNIT=vakr-inventory.service

container_of() {
    case $1 in
        east | west | sim | hirdir) echo "vakr-hirdir-$1" ;;
        *) return 1 ;;
    esac
}
remove_all() {
    docker rm --force vakr-hirdir-east vakr-hirdir-west vakr-hirdir-sim vakr-hirdir-hirdir \
        >/dev/null 2>&1
    docker network rm vakr-hirdir-inter vakr-hirdir-dev >/dev/null 2>&1
    return 0
}

hirdir() { on hirdir "$HIRDIR_PY" /lab/inv.py "$@"; }       # what a person does in hirdir
node() { on "$1" /opt/vakr/venv/bin/python /lab/node.py "${@:2}"; }  # what a vakr node knows
has() {
    # has NODE NAME FIELD VALUE: a device's column in metadata has this value. An empty
    # VALUE is one that could not be read, and never right.
    [ -n "$4" ] && [ "$(node "$1" get "$2" "$3" 2>/dev/null)" = "$4" ]
}
not_on() { says "no device $2" node "$1" get "$2" id; }
says() {
    # says TEXT CMD...: the command's output has the text, whatever its exit status.
    # What it said is kept, and shown when the text is missing.
    local text=$1 out
    shift
    out=$("$@" 2>&1)
    grep -qF -- "$text" <<<"$out" && return 0
    indent <<<"$out" >&3
    return 1
}
says_quietly() { says "$@" 3>/dev/null; }  # for a wait: the text is missing at first
fails() { ! "$@"; }
in_hirdir() {
    # in_hirdir NAME FIELD VALUE: what hirdir shows of a device's registration with vakr.
    # FIELD is 2 form, 3 status, 4 vakr's ID, 5 observed status, 6 its time, 7 vakr's own state.
    [ -n "$3" ] && [ "$(hirdir seen | awk -F'\t' -v name="$1" -v field="$2" '$1 == name {print $field}' | tail -1)" = "$3" ]
}
sync_once() {
    # sync_once NODE: what the timer starts. systemd allows five starts in 10 s. A start
    # while a run is still going, such as one the timer began, joins that run and pulls
    # nothing new, so wait up to 60 s for it to end first.
    local _
    for _ in $(seq 60); do
        case $(on "$1" systemctl show --property=ActiveState --value "$UNIT") in
            activating | deactivating) sleep 1 ;;
            *) break ;;
        esac
    done
    on "$1" systemctl reset-failed "$UNIT" 2>/dev/null
    on "$1" systemctl start "$UNIT"
}
unit_said() {
    # unit_said NODE TEXT: the journal of the unit's last run has the text. The journal
    # knows that run; systemctl forgets its ID once the unit has finished. journald may
    # store the unit's last lines a moment after systemctl returns, so ask for up to 10 s.
    local journal=(journalctl --no-pager -o cat -u "$UNIT" --invocation=0)
    for _ in 1 2 3 4 5 6 7 8 9; do
        says_quietly "$2" on "$1" "${journal[@]}" && return 0
        sleep 1
    done
    says "$2" on "$1" "${journal[@]}"
}
configure_source() {
    # configure_source NODE APPLY: [inventory.source], as docs/operations/inventory.md has it.
    # tee, because uutils install can't replace a file from /dev/stdin.
    on_in "$1" tee /etc/vakr/conf.d/60-hirdir.toml >/dev/null <<TOML || return 1
config_version = 5

[security]
allowed_target_cidrs = ["${DEV_PREFIX}0/24"]

[inventory.source]
kind = "hirdir"
bundle = "$HIRDIR_URL/api/v1/exports/netops?audience=vakr"
token = "hirdir"
default_credential = "lab"
address = "$HIRDIR_URL"
report_token = "hirdir-report"
apply = "$2"
TOML
    on "$1" vakr config validate && on "$1" systemctl restart vakr-api.service
}

collect_logs() {
    mkdir -p "$work/logs"
    for node in east west; do
        on "$node" journalctl -b --no-pager >"$work/logs/$node-journal.txt" 2>&1
        on "$node" vakr inventory plan >"$work/logs/$node-plan.txt" 2>&1
        on "$node" vakr check health >"$work/logs/$node-health.txt" 2>&1
    done
    on hirdir journalctl -b --no-pager >"$work/logs/hirdir-journal.txt" 2>&1
    hirdir seen >"$work/logs/hirdir-seen.tsv" 2>&1
    on sim cat /sim/snmpsim.log >"$work/logs/sim-snmpsim.log" 2>&1
    echo "hirdir-test: logs in $work/logs"
}
