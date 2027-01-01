#!/bin/bash
# Upgrades with apt under a running systemd, and the files they refuse (UPD-006,
# PKG-003, SVC-009, CFGM-003), run with `docker exec` inside a container booted from
# Dockerfile.systemd. packaging/package-test.sh runs it, beside systemd-test.sh on a
# node of its own.
#
# Environment: DEB_N, DEB_N1, DEBVER_N1 as for install-test.sh.
set -euo pipefail
: "${DEB_N:?}" "${DEB_N1:?}" "${DEBVER_N1:?}"
# shellcheck source=packaging/container/testlib.sh
source "$(dirname "${BASH_SOURCE[0]}")/testlib.sh"

active_since() { prop ActiveEnterTimestampMonotonic vakr.target; }
health_is() {
    # health_is STATUS TEXT [USER]: `vakr check health` exits with STATUS and says TEXT.
    local status=0 said
    said=$(runuser -u "${3:-root}" -- vakr check health) || status=$?
    [ "$status" = "$1" ] && grep -qF "$2" <<<"$said"
}

health_unknown() {
    # health_unknown TEXT USER: like `health_is 3`, but a build host whose clock is not
    # synchronized makes time_sync WARNING, which outranks UNKNOWN, so 1 is right then (E.52).
    local status=0 said
    said=$(runuser -u "$2" -- vakr check health) || status=$?
    grep -qF "$1" <<<"$said" || return 1
    [ "$status" = 3 ] || { [ "$status" = 1 ] && grep -qF "time_sync: the clock is not synchronized" <<<"$said"; }
}

stage_debs
apt_update

section "setup: release N with an inventory, a monitoring account, and both timers on"
# systemd-test.sh checks each of these steps; here one that fails ends the test. Both
# services run once, so the databases, the spool and the API's key are there to upgrade.
apt_get install "$DEB_N"
write_inventory
vakr inventory apply
useradd --system --no-create-home --shell /usr/sbin/nologin --groups vakr-view vakrview
install -d -m 0755 /etc/vakr/conf.d
systemctl start "${SERVICES[@]}"
systemctl stop "${SERVICES[@]}"
systemctl enable --now vakr-update.timer vakr-inventory.timer

section "upgrade restarts only what was running (PKG-003)"
systemctl start vakr.target
started=$(active_since)
apt_get install "$DEB_N1"
check "upgrade to $DEBVER_N1 left the running vakr.target active" \
    equals "$(systemctl is-active vakr.target)" active
check "it did not start the target again" equals "$(active_since)" "$started"
check "timer stays enabled across the upgrade" \
    equals "$(systemctl is-enabled vakr-update.timer)" enabled
check "so does the inventory timer" \
    equals "$(systemctl is-active vakr-inventory.timer)" active
systemctl stop vakr.target
apt_get install --reinstall "$DEB_N1"
check "upgrade leaves a stopped vakr.target stopped" \
    equals "$(systemctl is-active vakr.target)" inactive

section "an upgrade starts the services that systemd's start limit stopped (SVC-009, UPD-006)"
systemctl enable "${SERVICES[@]}" 2>/dev/null
systemctl start vakr.target
for _ in 1 2 3 4 5 6; do systemctl restart "${SERVICES[@]}" 2>/dev/null || true; done
check "systemd refuses a sixth start in ten minutes" services_are failed
check "check health is CRITICAL and names both services and the reason (OPS-T01)" health_is 2 \
    "services: ${SERVICES[0]} failed (start-limit-hit), ${SERVICES[1]} failed (start-limit-hit); see"
check "a monitoring account sees the same" \
    health_is 2 "services: ${SERVICES[0]} failed (start-limit-hit)" vakrview
apt_get install --reinstall "$DEB_N1"
check "both services run after the upgrade" services_are active
systemctl stop vakr-api.service
# shellcheck disable=SC2016  # bash -c expands it, with its own arguments
check "a service that a person stopped is no alarm (OPS-T01)" \
    bash -c 'vakr check health | grep -qF "services: $1 active, $2 inactive"' _ "${SERVICES[@]}"
collector=$(prop InvocationID vakr-collector.service)
apt_get install --reinstall "$DEB_N1"
check "an upgrade leaves a service that a person stopped stopped (PKG-003, E.50)" equals \
    "$(systemctl is-active vakr-collector.service vakr-api.service vakr.target | tr '\n' ' ')" \
    "active inactive active "
check "and restarts the one that ran" \
    test "$(prop InvocationID vakr-collector.service)" != "$collector"
systemctl start vakr-api.service

section "apt with a refused configuration file: told last, and collection goes on (CFGM-003, CFGM-T15)"
collector=$(prop MainPID vakr-collector.service)
cp /etc/vakr/inventory.toml /tmp/inventory.good
printf '[[devices]]\nname = "lab-rtr1"\naddress = "192.0.2.1"\ncredential = "lab-v2c"\n
[[interface_annotations]]\ndevice = "lab-rtr1"\nifname = "Gi0/0/0"\ncontracted_bps = 20000000000000\n' \
    >/etc/vakr/inventory.toml
check "apt succeeds" apt_get install --reinstall "$DEB_N1"
check "the package is not left half-configured" installed vakr
grep -A 12 '^vakr: ' /tmp/apt.log | sed 's/^/      /'
check "the message names the file, the line and the old key" grep -qE \
    'inventory.toml:9: interface_annotations\[0\]\.down_mbps: .*contracted_bps$' /tmp/apt.log
check "the command that finishes the update is the package's last line" \
    equals "$(grep -A 99 '^vakr: NOT FINISHED' /tmp/apt.log | grep '^vakr:\|^  sudo' | tail -n 1)" \
    "  sudo dpkg-reconfigure vakr"
check "the collector was not restarted, needrestart included" still_runs "$collector"
check "needrestart ran, and was held back" \
    bash -c 'grep -q "restarts being deferred" /tmp/apt.log && test -f /etc/needrestart/conf.d/vakr-unfinished.conf'
# shellcheck disable=SC2016  # bash -c expands it, with its own arguments
check "a later apt run of another package leaves the collector alone too" \
    bash -c 'apt-get -qq -y install --reinstall hostname >/dev/null && [ "$(systemctl show \
        -p MainPID --value vakr-collector.service)" = "$1" ]' _ "$collector"
check "check health warns that the installation is not finished (UPD-T07)" \
    health_is 1 "the installation is not finished; run \`sudo dpkg-reconfigure vakr\`" vakrview
check "vakr db migrate refuses as well, and says why" \
    bash -c '! vakr db migrate 2>/tmp/migrate.err && grep -q "nothing was migrated" /tmp/migrate.err'
systemctl restart vakr.target
check "a restart before the correction stops both services" services_are failed
check "check health names the exit code (OPS-T01)" health_is 2 \
    "${SERVICES[0]} failed (exit code 78), ${SERVICES[1]} failed (exit code 78); "
check "and the cause, and the command that shows it (E.50)" health_is 2 \
    "2 problems; run \`sudo vakr config validate\`, then \`sudo systemctl status"
cp /tmp/inventory.good /etc/vakr/inventory.toml
check "that command finishes the update" dpkg-reconfigure vakr
check "both services run again" services_are active
check "needrestart may restart vakr again, and self-update may start" \
    test ! -e /etc/needrestart/conf.d/vakr-unfinished.conf -a ! -e /var/lib/vakr-update/unfinished

section "a mistake in a file at the current version, saved while the services run (CFGM-T15, UPD-T07)"
collector=$(prop MainPID vakr-collector.service)
printf 'config_version = 5\n[[devices]]\nname = "lab-rtr1"\naddress = "192.0.2.1"\n
[[interface_annotations]]\ndevice = "lab-rtr1"\nifname = "Gi0/0/0"\ndown_mbps = 20000000000\n' \
    >/etc/vakr/inventory.toml
check "check health warns of it while collection goes on (OPS-T02)" \
    health_is 1 "next_start: a service would refuse the saved files at its next start: configuration invalid: \
invalid inventory file: 1 problem; run \`sudo vakr config validate\`"
check "an account that can't read the files doesn't call them wrong (OPS-T02)" \
    grep -qF "next_start: not checked: this account can't read /etc/vakr/config.toml; run as root" \
    <<<"$(runuser -u vakrview -- vakr check health)"
check "apt succeeds" apt_get install --reinstall "$DEB_N1"
check "the message names the file, the line and the key (E.50)" grep -q \
    '^  /etc/vakr/inventory.toml:9: interface_annotations\[0\].down_mbps: must be from' /tmp/apt.log
check "the collector was not restarted" still_runs "$collector"
cp /tmp/inventory.good /etc/vakr/inventory.toml
check "self-update doesn't start before that installation is finished (UPD-T07)" bash -c \
    '! vakr self-update --yes >/tmp/self-update.log && grep -q "sudo dpkg-reconfigure vakr" /tmp/self-update.log'
check "dpkg-reconfigure finishes the update" dpkg-reconfigure vakr
# shellcheck disable=SC2016  # bash -c expands it, with its own arguments
check "both services run, and the collector is a new process" \
    bash -c '! [ "$(systemctl show -p MainPID --value vakr-collector.service)" = "$1" ] &&
        systemctl is-active vakr-collector.service vakr-api.service' _ "$collector"
install -m 0600 -o root -g root /tmp/inventory.good /etc/vakr/inventory.toml
check "a file that the services' user can't read is refused too" \
    bash -c 'vakr config validate; [ $? = 78 ]'
check "check health run by root warns of it too (OPS-T02)" \
    health_is 1 "next_start: a service would refuse the saved files"
rm /etc/vakr/inventory.toml
install -m 0640 -o root -g vakr /tmp/inventory.good /etc/vakr/inventory.toml
check "after the correction the services would take the files (OPS-T02)" \
    grep -qF "next_start: the services would take the saved files" <<<"$(vakr check health)"
check "a vakr-view member gets UNKNOWN on a healthy node, not a warning (OPS-001)" \
    health_unknown "metadata_db: this account can't read /var/lib/vakr/metadata.db; run as root" vakrview
check "and is not told that the databases are missing (OPS-001)" \
    bash -c '! runuser -u vakrview -- vakr check health | grep -q "fresh install"'
install -d -m 0700 /etc/vakr/conf.d  # it is there already, and empty
echo '[telemetry]' >/etc/vakr/conf.d/50-site.toml
check "a conf.d that the services' user can't open is refused, not skipped (CONF-009)" bash -c \
    'vakr config validate 2>/tmp/closed.err; [ $? = 78 ] && grep -qF "cannot read /etc/vakr/conf.d: " /tmp/closed.err'
check "check health run by root warns of that folder (OPS-T02)" \
    health_is 1 "next_start: a service would refuse the saved files at its next start: configuration not readable"
chmod 0755 /etc/vakr/conf.d
printf '[telemetry]\nrollup_retention_days = 3654\n' >/etc/vakr/conf.d/50-site.toml
check "more than ten years of retention is refused (E.10)" bash -c \
    'vakr config validate 2>/tmp/years.err; [ $? = 78 ] && grep -q "must be at most 3653" /tmp/years.err'
rm /etc/vakr/conf.d/50-site.toml

section "vakr config edit corrects a file that stopped the collector (CONF-011, CFGM-T16)"
check "there is no policies.toml yet" test ! -e /etc/vakr/policies.toml
echo oops >/etc/vakr/policies.toml
systemctl restart vakr-collector.service 2>/dev/null || true
check "the collector refused it and stays down" \
    equals "$(systemctl is-failed vakr-collector.service)" failed
# shellcheck disable=SC2016  # the editor script expands $1 when it runs
printf '#!/bin/sh\necho "config_version = 5" >"$1"\n' >/tmp/editor.sh
chmod 0755 /tmp/editor.sh
check "the correction is saved" \
    bash -c 'EDITOR=/tmp/editor.sh vakr config edit policies.toml >/tmp/editor.log 2>&1'
sed 's/^/      /' /tmp/editor.log
check "the next step starts the collector, because a reload can't" equals \
    "$(tail -n 1 /tmp/editor.log)" \
    "next: run \`sudo systemctl restart vakr.target\`, because a service is down"
# shellcheck disable=SC2016  # the backquotes are text that sed matches
check "that command works" bash -c "$(sed -n 's/^next: run `sudo \([^`]*\)`.*/\1/p' /tmp/editor.log)"
check "both services run" services_are active
check "with the services up, an unchanged rule file needs no step" \
    bash -c '! EDITOR=true vakr config edit policies.toml | grep "^next: "'
rm /etc/vakr/policies.toml

section "a migration that fails: the services go on, and the message says how to finish (CFGM-T15)"
collector=$(prop MainPID vakr-collector.service)
mv /var/lib/vakr/metadata.db /tmp/metadata.db
echo "no database" >/var/lib/vakr/metadata.db
# shellcheck disable=SC2016  # bash -c expands it, with its own arguments
check "apt fails" bash -c '! apt-get -o Dpkg::Use-Pty=0 -y install --reinstall "$1" >/tmp/apt.log 2>&1' \
    _ "$DEB_N1"
sed -n '/^vakr: NOT/,/  sudo/p' /tmp/apt.log | sed 's/^/      /'
check "the message warns of a restart" grep -q '^vakr: DO NOT RESTART vakr' /tmp/apt.log
check "the collector was not restarted" still_runs "$collector"
mv /tmp/metadata.db /var/lib/vakr/metadata.db
check "the command in the message finishes the installation" \
    bash -c "$(sed -n 's/^  sudo //p' /tmp/apt.log | tail -n 1)"
# shellcheck disable=SC2016  # bash -c expands it, with its own arguments
check "both services run, and the package is configured" \
    bash -c 'systemctl is-active vakr-collector.service vakr-api.service && vakr db status &&
        dpkg-query -W -f="\${Status}" vakr | grep -qx "install ok installed"'

section "a service that runs without vakr.target is restarted too (PKG-003)"
systemctl stop vakr.target
systemctl start vakr-collector.service
collector=$(prop MainPID vakr-collector.service)
apt_get install --reinstall "$DEB_N1"
# shellcheck disable=SC2016  # bash -c expands it, with its own arguments
check "the collector is a new process" \
    bash -c '! [ "$(systemctl show -p MainPID --value vakr-collector.service)" = "$1" ]' _ "$collector"
check "only what ran was started" equals \
    "$(systemctl is-active vakr-collector.service vakr-api.service vakr.target | tr '\n' ' ')" \
    "active inactive inactive "

finish "systemd upgrade test"
