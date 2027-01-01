# Shared helpers for the package tests in a container (install-test.sh, systemd-test.sh,
# systemd-upgrade-test.sh), and for the host scripts that boot a node. Sourced, not executed.
# Each check prints PASS or FAIL and a failure is counted rather than aborting, so one run
# reports every problem.
# shellcheck shell=bash

export DEBIAN_FRONTEND=noninteractive
failures=0

# The docker options every systemd test node starts with. The five host scripts
# that boot one source this file for them: packaging/package-test.sh,
# packaging/github-update-test.sh, the run.sh of tests/system/hirdir and
# tests/system/mpos, and tests/system/resilience/group.sh. The collector's
# startup check opens an unprivileged ping socket (ADR-023, ICMP-012), so the
# vakr group must be inside
# net.ipv4.ping_group_range. Docker opens the range in each container it
# starts, but not when Docker itself runs in a user namespace, as it does
# nested in an unprivileged LXC container: the node then keeps the kernel
# default, which admits no group, and the collector exits 78. Setting the range
# here gives the node the same value everywhere. The top is 65535 because a
# user namespace refuses a GID outside its map, such as Docker's usual
# 2147483647.
# shellcheck disable=SC2034  # used by the scripts that source this file
ICMP_RANGE_OPT=(--sysctl "net.ipv4.ping_group_range=0 65535")
# systemd takes two kernel keys for each service it starts, and goes on without them where it may
# not. The kernel gives one user 200 by default, and no container starts once they are used up:
# eight booted nodes did that to every project on a host where Docker runs in an unprivileged
# container. vakr uses no keys, so a node may ask for none. (The host scripts start at the root.)
# shellcheck disable=SC2034  # used by the scripts that source this file
NO_KEYS_OPT=(--security-opt "seccomp=$PWD/packaging/container/no-kernel-keys.json")

pass() { printf 'PASS  %s\n' "$*"; }
fail() {
    printf 'FAIL  %s\n' "$*"
    failures=$((failures + 1))
}
check() {
    local what=$1
    shift
    if "$@" >/dev/null 2>&1; then pass "$what"; else fail "$what"; fi
}
# The time since the script started shows where a run's time goes.
section() { printf '\n== %s (at %d s)\n' "$*" "$SECONDS"; }
equals() { [ "$1" = "$2" ]; }
installed() { [ "$(dpkg-query -W -f='${Status}' "$1" 2>/dev/null)" = "install ok installed" ]; }
not_installed() { ! installed "$1"; }

# apt retries each download 3 times by itself, about 7 s, but a mirror caught mid-sync
# ("File has unexpected size ... Mirror sync in progress?") outlasts that. So the index
# refresh is tried whole, up to 3 times, 20 s apart; --error-on=any counts a failed fetch,
# which plain apt-get update only warns about. Installs are not retried: a retry could
# hide a real failure of the package under test. APT_UPDATE is the same loop as one command,
# for the harnesses that run apt in another container.
# shellcheck disable=SC2016  # $try expands in the shell that runs the loop
APT_UPDATE='for try in 1 2 3; do apt-get -qq --error-on=any update && break; if [ "$try" = 3 ]; then false; else echo "apt-get update failed; trying again in 20 s" >&2; sleep 20; fi; done'
apt_update() { eval "$APT_UPDATE"; }

apt_get() {
    # apt's own progress output is noise; show it only when apt fails.
    if ! apt-get -o Dpkg::Use-Pty=0 -y "$@" >/tmp/apt.log 2>&1; then
        cat /tmp/apt.log
        return 1
    fi
}

stage_debs() {
    # apt's sandbox user must be able to read local packages.
    mkdir -p /tmp/debs
    cp "$DEB_N" "$DEB_N1" /tmp/debs/
    chmod 0644 /tmp/debs/*.deb
    DEB_N=/tmp/debs/$(basename "$DEB_N")
    DEB_N1=/tmp/debs/$(basename "$DEB_N1")
}

# What the two tests on a booted node share.
prop() { systemctl show --property "$1" --value "$2"; }
SERVICES=(vakr-collector.service vakr-api.service)
services_are() { [ "$(systemctl is-active "${SERVICES[@]}" | sort -u)" = "$1" ]; }
still_runs() { [ "$(prop MainPID vakr-collector.service)" = "$1" ] && services_are active; }

write_inventory() {
    # write_inventory: one device that never answers, with a community made for this run
    # (kept in $community), as an operator writes the two files.
    community="ci$(head -c8 /dev/urandom | od -An -tx1 | tr -d ' \n')"
    printf '[credentials.lab-v2c]\nversion = "2c"\ncommunity = "%s"\n' "$community" \
        >/etc/vakr/secrets/credentials.toml
    chown root:vakr /etc/vakr/secrets/credentials.toml
    chmod 0640 /etc/vakr/secrets/credentials.toml
    printf '[[devices]]\nname = "lab-rtr1"\naddress = "192.0.2.1"\ncredential = "lab-v2c"\n' \
        >/etc/vakr/inventory.toml
}

# What the system tests with nodes of their own share, on the host.
free_network() {
    # free_network NAME BASE FIRST LAST: make the docker network NAME on the first free /24 from
    # BASE.FIRST.0 to BASE.LAST.0, BASE being two octets, and print its first three octets. Docker
    # refuses one that overlaps, so two runs never share one: nothing looks first and takes it later.
    # Each test has a range of its own: hirdir 74 to 85, resilience 86 to 95, two positions 100 to 163.
    local third said=""
    for ((third = $3; third <= $4; third++)); do
        said=$(docker network create --subnet "$2.$third.0/24" "$1" 2>&1) && { echo "$2.$third."; return 0; }
    done
    echo "none of $2.$3.0/24 to $2.$4.0/24 is free: $said" >&2
    return 1
}
remove_for_good() {
    # remove_for_good STATUS: the test's own remove_all, and after a stop (130 or 143) again for
    # 5 s. Docker still makes the container of a `docker run` that the stop cut off.
    remove_all
    [ "$1" -lt 128 ] || for _ in 1 2 3 4 5; do sleep 1; remove_all; done
}

finish() {
    section "summary"
    if [ "$failures" -gt 0 ]; then
        echo "$1: $failures check(s) FAILED"
        exit 1
    fi
    echo "$1: all checks passed"
}
