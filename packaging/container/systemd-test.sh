#!/bin/bash
# The units, the API, the web UI, the timers, self-update and removal under a
# running systemd (UPD-003, UPD-006, PKG-003, PKG-005, META-022), run with `docker
# exec` inside a container booted from Dockerfile.systemd. packaging/package-test.sh
# runs it, beside systemd-upgrade-test.sh on a node of its own: upgrades with apt.
#
# Environment: DEB_N, DEB_N1, PEP_N1 as for install-test.sh.
set -euo pipefail
: "${DEB_N:?}" "${DEB_N1:?}" "${PEP_N1:?}"
# shellcheck source=packaging/container/testlib.sh
source "$(dirname "${BASH_SOURCE[0]}")/testlib.sh"

# api_get PATH tcp|unix: GET from vakr-api with the bundled Python's http.client
# (the image has no curl); prints "<status> <body>".
cat >/tmp/api_get.py <<'PY'
import http.client, socket, sys
path, where = sys.argv[1], sys.argv[2]
class Unix(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(5)
        self.sock.connect("/run/vakr/api.sock")
conn = Unix("localhost", timeout=5) if where == "unix" else http.client.HTTPConnection("127.0.0.1", 8080, timeout=5)
conn.request("GET", path)
answer = conn.getresponse()
print(answer.status, answer.read().decode())
PY
chmod 0644 /tmp/api_get.py
api_get() { PYTHONDONTWRITEBYTECODE=1 /opt/vakr/venv/bin/python3 /tmp/api_get.py "$@"; }

# web_get PATH: GET a web UI path over loopback TCP; prints the status, the
# headers the web checks need, and the body (ADR-035, WEB-T10).
cat >/tmp/web_get.py <<'PY'
import http.client, sys
conn = http.client.HTTPConnection("127.0.0.1", 8080, timeout=5)
conn.request("GET", sys.argv[1], headers={"Accept-Encoding": "identity"})
answer = conn.getresponse()
body = answer.read().decode("utf-8", "replace")
print("status:", answer.status)
for name in ("content-type", "cache-control", "content-security-policy", "x-frame-options",
             "x-content-type-options", "referrer-policy"):
    print(f"{name}: {answer.getheader(name)}")
print("body:", body[:20000])
PY
chmod 0644 /tmp/web_get.py
web_get() { PYTHONDONTWRITEBYTECODE=1 /opt/vakr/venv/bin/python3 /tmp/web_get.py "$@"; }
api_get_as() { local user=$1; shift; runuser -u "$user" -- env PYTHONDONTWRITEBYTECODE=1 /opt/vakr/venv/bin/python3 /tmp/api_get.py "$@" 2>&1; }

stage_debs
apt_update

section "first install starts and enables nothing (PKG-003, UPD-003)"
apt_get install "$DEB_N"
for unit in vakr.target vakr-collector.service vakr-api.service vakr-update.service \
    vakr-update.timer vakr-inventory.service vakr-inventory.timer; do
    check "$unit loads cleanly" equals "$(prop LoadState "$unit")" loaded
done
check "units verify under the running systemd" \
    systemd-analyze verify vakr.target vakr-collector.service vakr-api.service \
    vakr-update.service vakr-update.timer vakr-inventory.service vakr-inventory.timer
check "vakr-collector.service is disabled" \
    equals "$(systemctl is-enabled vakr-collector.service)" disabled
check "vakr-api.service is disabled" equals "$(systemctl is-enabled vakr-api.service)" disabled
check "vakr-update.timer is disabled" equals "$(systemctl is-enabled vakr-update.timer)" disabled
check "vakr-update.timer is not running" equals "$(systemctl is-active vakr-update.timer)" inactive
check "vakr-inventory.timer is disabled (META-022)" \
    equals "$(systemctl is-enabled vakr-inventory.timer)" disabled
check "vakr.target is not running" equals "$(systemctl is-active vakr.target)" inactive

section "collector idles on an empty inventory, reloads, and stops cleanly (6.2, SVC-T01, SVC-T03)"
check "vakr-collector.service starts (READY=1 after its preflight)" \
    systemctl start vakr-collector.service
check "collector is active" equals "$(systemctl is-active vakr-collector.service)" active
check "collector runs as vakr" equals "$(prop User vakr-collector.service)" vakr
check "collector holds no raw-socket capability (ICMP-T07)" \
    bash -c '! systemctl show -p CapabilityBoundingSet --value vakr-collector.service | grep -qi raw'
check "systemctl reload vakr-collector" systemctl reload vakr-collector.service
sleep 2
check "collector is still active after reload" \
    equals "$(systemctl is-active vakr-collector.service)" active
check "systemctl stop vakr-collector" systemctl stop vakr-collector.service
check "collector exited 0" equals "$(prop ExecMainStatus vakr-collector.service)" 0
check "journal records a clean stop" \
    grep -q 'collector.stopped' <<<"$(journalctl -u vakr-collector.service --no-pager)"
check "collector registered its spool" test -d /var/lib/vakr/spool

section "check health says that the collector does not run any more (OPS-T03, E.95)"
stopped_says() {
    # stopped_says TEXT: the collector part of `vakr check health` holds TEXT. Other parts are red
    # here, on a node without credentials, so the exit status says nothing of it.
    local said
    said=$(vakr check health) || true
    grep -qF "collector: $1" <<<"$said"
}
check "a stop of some seconds is no alarm" stopped_says "stopped;"
# Its last report is 10 minutes old now, without the wait.
/opt/vakr/venv/bin/python3 - /var/lib/vakr/spool/*/trouble.json <<'PY'
import json, sys
from pathlib import Path
report = Path(sys.argv[1])
said = json.loads(report.read_text())
report.write_text(json.dumps(said | {"taken_us": said["taken_us"] - 600_000_000}))
PY
gone="vakr-collector.service does not run, so no device is polled; the last report of the collector is 10 min old; run"
check "stopped and disabled: it says so, and how to start it" \
    stopped_says "$gone \`sudo systemctl enable --now vakr-collector.service vakr.target\`"
systemctl enable --quiet vakr-collector.service vakr.target
check "stopped and enabled" stopped_says "$gone \`sudo systemctl start vakr-collector.service\`"
systemctl disable --quiet vakr-collector.service vakr.target
systemctl mask --quiet vakr-collector.service
check "masked" stopped_says "$gone \`sudo systemctl unmask vakr-collector.service\`, then"
systemctl unmask --quiet vakr-collector.service
systemctl start vakr-collector.service
check "started again: no alarm" bash -c '! vakr check health | grep -qF "does not run"'
systemctl stop vakr-collector.service

section "operator applies an inventory as root; database files stay vakr-owned (PKG-003, META-008)"
write_inventory
check "vakr inventory validate" vakr inventory validate
check "vakr inventory apply (run as root)" vakr inventory apply
check "the device is in the inventory" grep -q lab-rtr1 <<<"$(vakr inventory list)"
check "metadata database files stay vakr-owned" \
    bash -c '! find /var/lib/vakr -maxdepth 1 -name "metadata.db*" ! -user vakr | grep -q .'
check "vakr status shows the device" grep -q lab-rtr1 <<<"$(vakr status --json)"
check "the community never appears in command output" bash -c \
    "! { vakr inventory list; vakr inventory plan; vakr status --json; } 2>&1 | grep -qF '$community'"

section "API serves loopback HTTP and the local socket; strangers are refused (6.2, E.12)"
check "vakr-api.service starts (READY=1 after its startup checks)" systemctl start vakr-api.service
check "API is active" equals "$(systemctl is-active vakr-api.service)" active
check "API runs as vakr" equals "$(prop User vakr-api.service)" vakr
check "API holds no capability (15.3)" \
    bash -c '! systemctl show -p CapabilityBoundingSet --value vakr-api.service | grep -qi cap_'
check "loopback /api/v1/health/live answers 200 without auth" \
    grep -q '^200 ' <<<"$(api_get /api/v1/health/live tcp)"
check "loopback data needs a role (401 without a session)" \
    grep -q '^401 ' <<<"$(api_get /api/v1/devices tcp)"

section "the web UI is served same-origin with its CSP and cache headers (ADR-035, WEB-T10)"
check "the package installs the web build and its manifest" \
    test -f /opt/vakr/share/web/index.html -a -f /opt/vakr/share/web/vakr-web.json
check "the bundled packages' licence texts are installed" \
    test -f /opt/vakr/share/doc/web-licenses/echarts/NOTICE
check "the API read the web build at start" \
    grep -q 'api.web_ready' <<<"$(journalctl -u vakr-api.service --no-pager)"
index=$(web_get /)
# shellcheck disable=SC2016  # bash -c expands it, with its own arguments
check "the app's index answers 200 as HTML" \
    bash -c 'grep -q "^status: 200" <<<"$1" && grep -q "^content-type: text/html; charset=utf-8" <<<"$1"' _ "$index"
check "the index revalidates (Cache-Control: no-cache)" grep -q '^cache-control: no-cache$' <<<"$index"
check "the CSP allows the bootstrap only by its SHA-256 hash" \
    grep -qE "^content-security-policy: .*script-src 'self' 'sha256-[A-Za-z0-9+/]{43}='" <<<"$index"
# shellcheck disable=SC2016  # bash -c expands it, with its own arguments
check "the CSP has no unsafe-inline or unsafe-eval" \
    bash -c '! grep -qE "unsafe-(inline|eval)" <<<"$(grep "^content-security-policy" <<<"$1")"' _ "$index"
check "the CSP forbids framing, base URIs, and other origins" \
    grep -qE "^content-security-policy: .*connect-src 'self'.*base-uri 'none'.*frame-ancestors 'none'" <<<"$index"
# shellcheck disable=SC2016  # bash -c expands it, with its own arguments
check "the E.30 headers stay (DENY, nosniff, no-referrer)" \
    bash -c 'grep -q "^x-frame-options: DENY" <<<"$1" && grep -q "^x-content-type-options: nosniff" <<<"$1" && grep -q "^referrer-policy: no-referrer" <<<"$1"' _ "$index"
asset=$(grep -oE '/_app/immutable/[^"]+\.js' <<<"$index" | head -n 1)
check "the index references a hashed immutable asset" test -n "$asset"
immutable=$(web_get "$asset")
check "the immutable asset is cached for a year" \
    grep -q '^cache-control: public, max-age=31536000, immutable$' <<<"$immutable"
check "the immutable asset is JavaScript" grep -q '^content-type: text/javascript' <<<"$immutable"
check "a deep link gets the app (single-page fallback)" \
    grep -q '^status: 200' <<<"$(web_get /devices/0190a3c4-0000-7000-8000-00000000002a)"
check "an unknown API path keeps the JSON envelope" \
    grep -q '"code":"not_found"' <<<"$(web_get /api/v1/no-such-endpoint)"
# shellcheck disable=SC2016  # bash -c expands it, with its own arguments
check "the socket is /run/vakr/api.sock, mode 0666, in /run/vakr 0751 (E.30)" \
    bash -c '[ "$(stat -c %a /run/vakr/api.sock)" = 666 ] && [ "$(stat -c %a /run/vakr)" = 751 ]'
check "root on the socket is admin (E.12)" \
    grep -q '"role":"admin"' <<<"$(api_get /api/v1/auth/session unix)"
check "root on the socket gets /api/v1/health/live" grep -q '^200 ' <<<"$(api_get /api/v1/health/live unix)"
check "an unprivileged account is refused on the socket (403 peer_refused)" \
    grep -q '^403 .*peer_refused' <<<"$(api_get_as nobody /api/v1/health/live unix)"
check "create a vakr-view member" \
    useradd --system --no-create-home --shell /usr/sbin/nologin --groups vakr-view vakrview
check "a vakr-view member is viewer on the socket (E.30 #16, E.45 #6)" \
    grep -q '"role":"viewer"' <<<"$(api_get_as vakrview /api/v1/auth/session unix)"
check "vakr status as a vakr-view member reads through the socket (E.29 #10)" \
    grep -q '^data: vakr-api socket$' <<<"$(runuser -u vakrview -- vakr status 2>&1)"
check "a vakr-view member cannot read /etc/vakr/secrets" \
    bash -c '! runuser -u vakrview -- ls /etc/vakr/secrets >/dev/null 2>&1'
check "vakr check health asks the API over its socket" grep -q 'api: ready' <<<"$(vakr check health)"
check "the API serves beside the running collector (SQLite WAL, both as vakr)" \
    systemctl start vakr-collector.service
sleep 2
check "collectors list shows the running collector" \
    grep -q '"position"' <<<"$(api_get /api/v1/collectors unix)"
check "metadata stays vakr-owned with both services running" \
    bash -c '! find /var/lib/vakr -maxdepth 1 -name "*.db*" ! -user vakr | grep -q .'
# shellcheck disable=SC2016  # bash -c expands it, with its own arguments
check "the collector's metrics snapshot is 0640 vakr:vakr in /run/vakr (E.33)" \
    bash -c '[ "$(stat -c "%a %U %G" /run/vakr/collector-metrics.json)" = "640 vakr vakr" ]'
metrics=$(api_get /api/v1/metrics unix)
check "metrics over the socket report the running collector (OBS-001, E.33)" \
    grep -q '^vakr_collector_metrics_up{reason="ok"} 1$' <<<"$metrics"
# shellcheck disable=SC2016  # bash -c expands it, with its own arguments
check "metrics carry both processes and the inventory (OBS-T01)" \
    bash -c 'grep -q "process=\"collector\"" <<<"$1" && grep -q "process=\"api\"" <<<"$1" &&
             grep -q "^vakr_state_metrics_up{reason=\"ok\"} 1$" <<<"$1"' _ "$metrics"
check "metrics refuse an anonymous TCP caller (OBS-T02)" \
    grep -q '^401 ' <<<"$(api_get /api/v1/metrics tcp)"
systemctl stop vakr-collector.service
check "a clean collector stop removes its metrics snapshot (E.33)" \
    test ! -e /run/vakr/collector-metrics.json
check "systemctl stop vakr-api" systemctl stop vakr-api.service
check "API exited 0" equals "$(prop ExecMainStatus vakr-api.service)" 0
check "the socket is removed at stop" test ! -e /run/vakr/api.sock
check "journal records a clean API stop" \
    grep -q 'api.stopped' <<<"$(journalctl -u vakr-api.service --no-pager)"
# shellcheck disable=SC2016  # bash -c expands it, with its own arguments
check "the auth key exists, 0600 vakr (E.12)" \
    bash -c '[ "$(stat -c "%a %U" /var/lib/vakr/auth.key)" = "600 vakr" ]'

section "operator enables the daily update timer (UPD-003)"
check "systemctl enable --now vakr-update.timer" systemctl enable --now vakr-update.timer
check "timer is active" equals "$(systemctl is-active vakr-update.timer)" active
# systemd normalises OnCalendar=daily to this calendar expression.
check "timer runs daily" grep -qF 'OnCalendar=*-*-* 00:00:00' <<<"$(prop TimersCalendar vakr-update.timer)"
check "timer delay is randomised up to 4h" \
    equals "$(prop RandomizedDelayUSec vakr-update.timer)" 4h
check "timer is persistent" equals "$(prop Persistent vakr-update.timer)" yes
check "timer triggers vakr-update.service" \
    equals "$(prop Triggers vakr-update.timer)" vakr-update.service
check "update service is a oneshot" equals "$(prop Type vakr-update.service)" oneshot

section "the hourly inventory timer pulls and applies hirdir's bundle (META-022, E.43)"
check "systemctl enable --now vakr-inventory.timer" systemctl enable --now vakr-inventory.timer
check "timer runs hourly" \
    grep -qF 'OnCalendar=*-*-* *:00:00' <<<"$(prop TimersCalendar vakr-inventory.timer)"
check "timer delay is randomised up to 5 min" \
    equals "$(prop RandomizedDelayUSec vakr-inventory.timer)" 5min
check "without a source its unit does nothing, and succeeds" systemctl start vakr-inventory.service
check "its journal says so" \
    grep -q 'nothing to do: no inventory source' <<<"$(journalctl -u vakr-inventory.service --no-pager)"
mkdir -p /srv/hirdir /etc/vakr/conf.d
bundle() { # one device with the box ticked ("registered") or cleared ("removed")
    cat >/srv/hirdir/bundle.json <<JSON
{"contract": "netops/exchange/1", "contract_version": "1.0.0", "mode": "full", "audience": "vakr",
 "producer": {"system": "hirdir", "version": "0.9.23"}, "generated_at": "2026-12-14T12:00:00Z",
 "regions": [], "sites": [], "operators": [], "circuits": [], "tombstones": [],
 "devices": [{"id": "0193a8e2-6c1f-7a10-8b2c-000000000001",
  "hid": "0193a8e2-6c1f-7a10-8b2c-000000000001", "record_status": "active",
  "updated_at": "2026-12-14T09:00:00Z", "name": "hirdir-rtr", "site_id": null, "form": "single",
  "management_addresses": [{"address": "192.0.2.77", "primary": true}], "replaces": [],
  "registrations": [{"system": "vakr", "status": "$1", "id": null}]}]}
JSON
}
bundle registered
cat >/etc/vakr/conf.d/50-hirdir.toml <<'TOML'
[security]
allowed_target_cidrs = ["192.0.2.0/24"]
[inventory.source]
kind = "hirdir"
bundle = "/srv/hirdir/bundle.json"
apply = "auto"
TOML
inventory_list() { vakr inventory list --json; }
check "before a person applied a plan, the unit leaves it and fails" \
    bash -c '! systemctl start vakr-inventory.service'
check "the health check says why" \
    grep -q 'nobody has applied a plan on this node yet' <<<"$(vakr check health 2>&1)"
check "the kept files belong to vakr" \
    equals "$(stat -c '%a %U:%G' /var/lib/vakr/inventory/hirdir.json)" "640 vakr:vakr"
check "a person applies the first plan" vakr inventory apply
check "the device is there" grep -q '"state": "enabled"' <<<"$(inventory_list)"
bundle removed
check "then the unit applies a change without a person" systemctl start vakr-inventory.service
check "and the device is stopped" grep -q '"state": "disabled"' <<<"$(inventory_list)"
check "with the timer on, the health check is content" \
    bash -c 'vakr check health 2>&1 | grep -q "inventory_source: pulled"'
systemctl stop vakr-inventory.timer
check "with the timer off, it warns, because the timer should apply" \
    grep -q 'vakr-inventory.timer is off' <<<"$(vakr check health 2>&1)"
systemctl start vakr-inventory.timer
# The unit's hardening must leave name lookup and TCP alone: nothing listens on the port, so
# "refused" proves that the name was found and that the connection was tried.
echo '127.0.0.1 hirdir.example.net' >>/etc/hosts
cp -a /etc/vakr/secrets/credentials.toml /tmp/credentials.keep 2>/dev/null || true
printf '\n[secrets]\nhirdir = "not-a-real-token"\n' >>/etc/vakr/secrets/credentials.toml
chown root:vakr /etc/vakr/secrets/credentials.toml && chmod 0640 /etc/vakr/secrets/credentials.toml
# More starts follow than systemd allows in 10 s; the timer asks for one an hour.
allow_start() { systemctl reset-failed vakr-inventory.service; }
allow_start
bundle registered # so that the report has a row
check "the unit takes the device up again" systemctl start vakr-inventory.service
check "and it is polled" grep -q '"state": "enabled"' <<<"$(inventory_list)"
sed -i -e 's#^bundle = .*#bundle = "https://hirdir.example.net:9/x"\ntoken = "hirdir"#' \
    -e '$a address = "https://hirdir.example.net:9"\nreport_token = "hirdir"' \
    /etc/vakr/conf.d/50-hirdir.toml
check "the unit fails when hirdir does not answer" bash -c '! systemctl start vakr-inventory.service'
check "it reads the token, finds the name and tries the connection" \
    grep -qi 'the pull failed: .*refused' <<<"$(journalctl -u vakr-inventory.service -n 20 --no-pager)"
check "so does the report, which reads both databases first (META-023)" \
    grep -qi 'the report failed: .*refused' \
    <<<"$(journalctl -u vakr-inventory.service -n 20 --no-pager)"
check "the health check knows the reason of that run" \
    grep -q 'the last pull from hirdir failed' <<<"$(vakr check health 2>&1)"
sed -i 's#^bundle = .*#bundle = "/srv/hirdir/bundle.json"#' /etc/vakr/conf.d/50-hirdir.toml
sed -i '/^report_token/d' /etc/vakr/conf.d/50-hirdir.toml
allow_start
check "the next run is well" systemctl start vakr-inventory.service
chown -R root:root /var/lib/vakr/inventory
check "a run that can't write its record fails" bash -c '! systemctl start vakr-inventory.service'
check "and says so in the journal" \
    grep -q "this node can't keep the bundle" \
    <<<"$(journalctl -u vakr-inventory.service -n 8 --no-pager)"
check "the health check finds that out from systemd" \
    grep -q 'could not write down why' <<<"$(vakr check health 2>&1)"
chown -R vakr:vakr /var/lib/vakr/inventory
check "the report by hand shows the device" \
    grep -q '^  hirdir-rtr: ' <<<"$(vakr inventory report --dry-run 2>&1)"
if [ -e /tmp/credentials.keep ]; then
    mv /tmp/credentials.keep /etc/vakr/secrets/credentials.toml
else
    rm /etc/vakr/secrets/credentials.toml
fi
check "vakr device add is refused, and names hirdir (META-020)" \
    grep -q "hirdir adds the devices" <<<"$(vakr device add x 192.0.2.78 2>&1)"
rm /etc/vakr/conf.d/50-hirdir.toml
check "vakr inventory adopt gives the device back" vakr inventory adopt
check "vakr retires it" vakr device remove hirdir-rtr

section "self-update takes back a release on which the collector does not run (UPD-006, UPD-T06)"
systemctl enable "${SERVICES[@]}" 2>/dev/null
systemctl start vakr.target
printf '\n[update]\nhealth_settle_seconds = 2\n' >>/etc/vakr/config.toml
ssh-keygen -q -t ed25519 -N '' -f /tmp/test-signer
self_update() {
    # self_update DEB: install DEB as an operator does, signed by this run's key.
    (cd /tmp/debs && sha256sum "$(basename "$1")" >SHA256SUMS && rm -f SHA256SUMS.sig &&
        ssh-keygen -q -Y sign -f /tmp/test-signer -n vakr-release SHA256SUMS)
    echo "vakr-release namespaces=\"vakr-release\" $(cut -d' ' -f1,2 /tmp/test-signer.pub)" \
        >>/opt/vakr/share/release-signers
    vakr self-update --yes --file "$1" --sums /tmp/debs/SHA256SUMS --sig /tmp/debs/SHA256SUMS.sig \
        >/tmp/self-update.log 2>&1
}
refused() { ! "$@"; }
check "an update whose services run again succeeds" self_update "$DEB_N1"
check "it says which services run" \
    grep -q "running after the update: ${SERVICES[0]}, ${SERVICES[1]}" /tmp/self-update.log
collector=$(prop MainPID vakr-collector.service)
mkdir -p /etc/vakr/conf.d
echo 'typo = 1' >/etc/vakr/conf.d/90-typo.toml
check "with a mistake in a file, an update stops before it changes anything (UPD-T07)" \
    refused self_update "$DEB_N"
# shellcheck disable=SC2016  # bash -c expands it, with its own arguments
check "it says that a restart would stop the services, and why" bash -c \
    'grep -q "a restart would stop the services that run now" "$1" && grep -q "90-typo.toml:1: typo" "$1"' \
    _ /tmp/self-update.log
check "the collector still runs the same process" still_runs "$collector"
check "and the installed release is the same" equals "$(vakr --version)" "vakr $PEP_N1"
rm /etc/vakr/conf.d/90-typo.toml
mkdir -p /etc/systemd/system/vakr-collector.service.d
printf '[Service]\nExecStartPre=/bin/sh -c "/opt/vakr/venv/bin/vakr --version | grep -qxF \\"vakr %s\\""\n' \
    "$PEP_N1" >/etc/systemd/system/vakr-collector.service.d/test.conf
systemctl daemon-reload
check "an update after which the collector does not start fails" \
    refused self_update "$DEB_N"
grep '^vakr self-update:' /tmp/self-update.log | sed 's/^/      /'
check "it names the service" \
    grep -q "failed: not running after the update: ${SERVICES[0]}" /tmp/self-update.log
check "the previous release is back" equals "$(vakr --version)" "vakr $PEP_N1"
check "and both services run on it" services_are active
rm -r /etc/systemd/system/vakr-collector.service.d
systemctl daemon-reload

section "remove stops units; purge removes enablement links (PKG-005)"
systemctl start vakr.target vakr-collector.service vakr-api.service
apt_get remove vakr
check "remove stopped the timer" equals "$(systemctl is-active vakr-update.timer)" inactive
check "remove stopped the inventory timer" \
    equals "$(systemctl is-active vakr-inventory.timer)" inactive
check "remove stopped the collector" bash -c '! systemctl is-active --quiet vakr-collector.service'
check "remove stopped the API" bash -c '! systemctl is-active --quiet vakr-api.service'
check "remove stopped vakr.target" equals "$(systemctl is-active vakr.target)" inactive
apt_get purge vakr
check "purge removed the timer's enablement link" \
    test ! -e /etc/systemd/system/timers.target.wants/vakr-update.timer

finish "systemd test"
