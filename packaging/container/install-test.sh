#!/bin/bash
# Install, remove, reinstall, upgrade, and purge the vakr .deb in a fresh
# ubuntu:26.04 container (PKG-002..PKG-005, CFGM-005, UPD-003, VER-001).
# packaging/package-test.sh runs it; it changes the system, so never run it
# on a real host.
#
# Environment:
#   DEB_N, DEB_N1         package files for release N and test release N+1
#   DEBVER_N, DEBVER_N1   their dpkg versions
#   PEP_N, PEP_N1         the `vakr --version` each must report (PEP 440 form)
#   PYTHON_MINOR          the bundled interpreter's version (.python-version)
set -euo pipefail
: "${DEB_N:?}" "${DEB_N1:?}" "${DEBVER_N:?}" "${DEBVER_N1:?}" "${PEP_N:?}" "${PEP_N1:?}"
: "${PYTHON_MINOR:?}"
# shellcheck source=packaging/container/testlib.sh
source "$(dirname "${BASH_SOURCE[0]}")/testlib.sh"

CONFIG=/etc/vakr/config.toml

owner_mode() { [ "$(stat -c '%a %U %G' "$1")" = "$2" ]; }
config_sum() { sha256sum "$CONFIG" | cut -d' ' -f1; }

unexpected_paths() {
    # Every packaged file lives under /opt/vakr except the OS integration
    # points PKG-002 allows plus Debian's copyright, changelog, and overrides.
    dpkg-query -L vakr | while IFS= read -r path; do
        if [ -d "$path" ] && [ ! -L "$path" ]; then continue; fi
        case $path in
            /opt/vakr/* | /usr/bin/vakr | /usr/lib/systemd/system/vakr*) ;;
            /usr/lib/sysusers.d/vakr.conf | /usr/lib/tmpfiles.d/vakr.conf) ;;
            /usr/share/doc/vakr/copyright | /usr/share/doc/vakr/changelog.gz) ;;
            /usr/share/lintian/overrides/vakr) ;;
            *) echo "$path" ;;
        esac
    done
}

unowned_files() {
    # Anything under /opt/vakr that dpkg does not own was written at run time
    # (for example bytecode by root) and would block a clean removal.
    comm -23 <(find /opt/vakr | sort) <(dpkg-query -L vakr | sort)
}

check_installed_release() {
    local debver=$1 pep=$2
    check "dpkg reports version $debver" equals "$(dpkg-query -W -f='${Version}' vakr)" "$debver"
    check "vakr --version prints 'vakr $pep' (VER-001)" equals "$(vakr --version)" "vakr $pep"
    check "dpkg --verify finds no changed files" equals "$(dpkg --verify vakr)" ""
    check "nothing unowned was written under /opt/vakr" equals "$(unowned_files)" ""
}

check_layout() {
    check "files outside /opt/vakr are only OS integration points (PKG-002)" \
        equals "$(unexpected_paths)" ""
    check "/usr/bin/vakr links to /opt/vakr/venv/bin/vakr" \
        equals "$(readlink /usr/bin/vakr)" /opt/vakr/venv/bin/vakr
    check "venv runs the bundled Python $PYTHON_MINOR, not the system one" \
        /opt/vakr/venv/bin/python3 -c 'import sys
assert "%d.%d" % sys.version_info[:2] == sys.argv[1]
assert sys.base_prefix == "/opt/vakr/python"' "$PYTHON_MINOR"
    check "no dpkg conffiles (CFGM-005)" equals "$(dpkg-query -W -f='${Conffiles}' vakr)" ""
    local dep
    for dep in ca-certificates openssh-client openssl systemd tzdata; do
        check "depends on $dep" grep -qw "$dep" <<<"$(dpkg-query -W -f='${Depends}' vakr)"
    done
    # ubuntu:26.04 ships without tzdata, so this fails if the dependency goes.
    check "the bundled Python resolves an IANA zone (TIME-002, TIME-003)" \
        /opt/vakr/venv/bin/python3 -c 'import zoneinfo; zoneinfo.ZoneInfo("America/Chicago")'
    check "recommended snmp is installed" installed snmp
    check "release signers file is installed" test -s /opt/vakr/share/release-signers
    check "ssh-keygen is available for signature checks" command -v ssh-keygen
}

check_accounts_and_dirs() {
    check "user vakr: home /var/lib/vakr, shell nologin (PKG-003)" \
        equals "$(getent passwd vakr | cut -d: -f6,7)" "/var/lib/vakr:/usr/sbin/nologin"
    check "group vakr exists" getent group vakr
    check "group vakr-admin exists" getent group vakr-admin
    check "group vakr-view exists (E.12)" getent group vakr-view
    check "/run/vakr is 0751 vakr:vakr" owner_mode /run/vakr "751 vakr vakr"
    check "/var/lib/vakr is 0750 vakr:vakr" owner_mode /var/lib/vakr "750 vakr vakr"
    check "/var/lib/vakr/backups is 0700 vakr:vakr" owner_mode /var/lib/vakr/backups "700 vakr vakr"
    check "/var/lib/vakr-update is 0755 root:root (UPD-005)" owner_mode /var/lib/vakr-update "755 root root"
    check "/var/lib/vakr-update/backups is 0700 root:root" \
        owner_mode /var/lib/vakr-update/backups "700 root root"
    check "/var/cache/vakr is 0750 root:vakr" owner_mode /var/cache/vakr "750 root vakr"
    check "/etc/vakr is 0755 root:vakr" owner_mode /etc/vakr "755 root vakr"
    check "/etc/vakr/secrets is 0750 root:vakr" owner_mode /etc/vakr/secrets "750 root vakr"
    check "/etc/vakr/tls/ca.d is 0755 root:root" owner_mode /etc/vakr/tls/ca.d "755 root root"
    check "postinst created $CONFIG as 0640 root:vakr" owner_mode "$CONFIG" "640 root vakr"
    check "vakr-api.service is not enabled (PKG-003)" \
        test ! -e /etc/systemd/system/vakr.target.wants/vakr-api.service
    check "vakr-update.timer is not enabled (UPD-003)" \
        test ! -e /etc/systemd/system/timers.target.wants/vakr-update.timer
    check "vakr.target is not enabled before vakr setup (PKG-003)" \
        test ! -e /etc/systemd/system/multi-user.target.wants/vakr.target
}

check_commands() {
    local health doctor health_rc=0 doctor_rc=0
    health=$(vakr check health) || health_rc=$?
    check "vakr check health runs (exit $health_rc: $health)" \
        test "$health_rc" -le 3 -a "${health:0:5}" = "VAKR "
    doctor=$(vakr doctor) || doctor_rc=$?
    check "vakr doctor runs (exit $doctor_rc)" test "$doctor_rc" -le 3 -a -n "$doctor"
    printf '%s\n' "$doctor" | sed 's/^/      /'
}

stage_debs
# Ubuntu's main component alone, as in Dockerfile.systemd: smaller package lists.
sed -i 's/^Components: .*/Components: main/' /etc/apt/sources.list.d/ubuntu.sources
apt_update

section "install release N ($DEBVER_N)"
apt_get install "$DEB_N"
check "package is installed" installed vakr
check_layout
check_accounts_and_dirs
check_commands
check_installed_release "$DEBVER_N" "$PEP_N"

section "vakr config edit saves only what the services take (CONF-011, CFGM-T16)"
cat >/tmp/editor.sh <<'SH'
#!/bin/sh
stat -c '%a %U %n' "$(dirname "$1")" >/tmp/editor.folder
cp "$1" "$1~"
cp /tmp/editor.next "$1"
SH
chmod 0755 /tmp/editor.sh
# edit STATUS FILE: the exit status that vakr must have; nobody answers its question.
edit() {
    local rc=0
    (umask 077 && EDITOR=/tmp/editor.sh vakr config edit "$2") \
        </dev/null >/tmp/editor.log 2>&1 || rc=$?
    test "$rc" = "$1" || { sed 's/^/      /' /tmp/editor.log >&2; return 1; }
}
SECRETS=/etc/vakr/secrets/credentials.toml
cp -p "$CONFIG" /tmp/config.keep
printf '[credentials.lab]\nversion = "2c"\ncommunity = "not-a-real-one"\n' >/tmp/editor.next
check "it makes credentials.toml" edit 0 credentials.toml
check "as 0640 root:vakr" owner_mode "$SECRETS" "640 root vakr"
check "which the services' user can read" runuser -u vakr -- vakr credentials check
check "the copy was in a folder in /run that only root can open" \
    grep -qx '700 root /run/vakr-edit-[^/]*' /tmp/editor.folder
check "and is gone, with the editor's own backup" \
    equals "$(find /run /tmp /var/tmp /etc/vakr -name 'credentials.toml*')" "$SECRETS"
echo '[credentials.lab' >/tmp/editor.next
check "a mistake is refused" edit 78 credentials.toml
check "and the file is as it was" grep -q not-a-real-one "$SECRETS"
printf 'config_version = 5\n[scheduler]\nworkers = 20\n' >/tmp/editor.next
check "it changes config.toml" edit 0 config.toml
check "which stays 0640 root:vakr" owner_mode "$CONFIG" "640 root vakr"
check "the old config.toml is in the backup" \
    bash -c 'cmp /var/lib/vakr/config-backups/*/config.toml /tmp/config.keep'
check "no backup holds a secret" bash -c '! grep -rq not-a-real-one /var/lib/vakr /tmp/editor.log'
check "it makes a drop-in, and conf.d" edit 0 conf.d/50-lab.toml
check "conf.d is 0755, whatever the umask" owner_mode /etc/vakr/conf.d "755 root root"
chown root:root "$SECRETS"
chmod 0600 "$SECRETS"
echo '# a note' >>/tmp/editor.next
check "a file that the services' user can't read is named after the save" edit 78 conf.d/50-lab.toml
check "by its path" grep -q "cannot read $SECRETS: Permission denied" /tmp/editor.log
check "and the edited file was saved" grep -q '^# a note' /etc/vakr/conf.d/50-lab.toml
rm -r /etc/vakr/conf.d /etc/vakr/secrets/credentials.toml /var/lib/vakr/config-backups
mv /tmp/config.keep "$CONFIG"

section "remove keeps configuration and data (PKG-005)"
echo "# operator edit made by the package test" >>"$CONFIG"
before=$(config_sum)
touch /var/lib/vakr/history.sentinel
apt_get remove vakr
check "package is no longer installed" not_installed vakr
check "/opt/vakr is gone" test ! -e /opt/vakr
check "/usr/bin/vakr is gone" test ! -e /usr/bin/vakr
check "$CONFIG is kept unchanged" equals "$(config_sum)" "$before"
check "/var/lib/vakr data is kept" test -e /var/lib/vakr/history.sentinel
check "user vakr is kept" getent passwd vakr

section "an installation that refuses a file migrates no database (CFGM-T15)"
mv /var/lib/vakr/metadata.db /tmp/metadata.db
mkdir -p /etc/vakr/conf.d
echo "typo = 1" >/etc/vakr/conf.d/90-typo.toml
check "apt succeeds" apt_get install "$DEB_N"
sed -n '/^vakr: NOT/,/dpkg-reconfigure/p' /tmp/apt.log | sed 's/^/      /'
check "the message names the file and the line" \
    grep -q '^  /etc/vakr/conf.d/90-typo.toml:1: typo: ' /tmp/apt.log
check "nothing is said of services, for none runs" bash -c '! grep -q "DO NOT RESTART" /tmp/apt.log'
check "no database was made or migrated" test ! -e /var/lib/vakr/metadata.db
rm /etc/vakr/conf.d/90-typo.toml
check "the command in the message finishes the installation" dpkg-reconfigure vakr
check "both databases are at the current schema now" vakr db status
mv /tmp/metadata.db /var/lib/vakr/metadata.db
apt_get remove vakr

section "reinstall release N"
apt_get install "$DEB_N"
check "reinstall leaves the operator's config untouched" equals "$(config_sum)" "$before"
check_installed_release "$DEBVER_N" "$PEP_N"

section "upgrade N ($DEBVER_N) -> N+1 ($DEBVER_N1)"
# A 0.2.x self-update leaves the backups directory root-owned (its own mkdir);
# the next package's postinst must give it back before `vakr db migrate`.
chown root:root /var/lib/vakr/backups
apt_get install "$DEB_N1"
check "the upgrade gives /var/lib/vakr/backups back to vakr" \
    owner_mode /var/lib/vakr/backups "700 vakr vakr"
check "vakr db backup writes there after the upgrade" vakr db backup
check "upgrade keeps the operator's config byte for byte (CFGM-005)" \
    equals "$(config_sum)" "$before"
check_installed_release "$DEBVER_N1" "$PEP_N1"

section "purge removes configuration, keeps telemetry history (PKG-005)"
purge_log=$(apt-get -o Dpkg::Use-Pty=0 -y purge vakr 2>&1)
check "purge prints the kept-history notice" \
    grep -q "kept telemetry history in /var/lib/vakr" <<<"$purge_log"
printf '%s\n' "$purge_log" | grep '^vakr:' | sed 's/^/      /'
check "/etc/vakr is removed" test ! -e /etc/vakr
check "/var/cache/vakr is removed" test ! -e /var/cache/vakr
check "/var/lib/vakr-update is removed (its archives hold configuration)" test ! -e /var/lib/vakr-update
check "/var/lib/vakr history is kept" test -e /var/lib/vakr/history.sentinel
check "dpkg no longer lists vakr" not_installed vakr
check "user vakr is kept so kept files have an owner" getent passwd vakr

finish "install test"
