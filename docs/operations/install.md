# Installing vakr

vakr ships as one `.deb` for Ubuntu 26.04 LTS on amd64 (PKG-001). The package is self-contained: it brings its own Python 3.15 interpreter and a locked virtual environment under `/opt/vakr`, so the host's system Python and its upgrades do not affect it. This page covers a first installation from a GitHub release, what the package puts where, the first commands to run, and turning on automatic updates.

## Contents

- [Before you start](#before-you-start)
- [1. Download a release](#1-download-a-release)
- [2. Verify the download](#2-verify-the-download)
- [3. Install the package](#3-install-the-package)
- [What the package installs](#what-the-package-installs)
- [First run](#first-run)
- [Monitoring vakr with CheckMK or Nagios](#monitoring-vakr-with-checkmk-or-nagios)
- [Automatic updates](#automatic-updates)
- [Proxies, TLS inspection, and updates](#proxies-tls-inspection-and-updates)
- [Upgrade, removal, and purge](#upgrade-removal-and-purge)

## Before you start

You need:

- Ubuntu 26.04 LTS on amd64, with `sudo`;
- `curl` and `ssh-keygen` for the download and signature check. Minimal images may lack them: `sudo apt install curl openssh-client`. The package itself depends on `openssh-client`, so later self-updates need nothing extra;
- outbound HTTPS to `github.com` and GitHub's download hosts (`*.githubusercontent.com`), directly or through a proxy. A host without GitHub access can install files you copy to it.

Releases are listed at <https://github.com/robert-patrick-texas/vakr/releases>. Every release is a normal release, not marked *pre-release*.

## 1. Download a release

Each release has three files you need: the package, `SHA256SUMS`, and its signature `SHA256SUMS.sig`. These commands find the newest release and download them:

```sh
repo=robert-patrick-texas/vakr
# The newest release, release candidates included: the list self-update reads.
# To install a particular release instead, replace this with version=1.4.0
version=$(curl -fsSL "https://api.github.com/repos/$repo/releases?per_page=1" |
    sed -n 's/^ *"tag_name": *"v\([^"]*\)".*/\1/p')
echo "release: ${version:?not found; check the network or proxy, or set version yourself}"
debver=$(printf '%s\n' "$version" | sed 's/-rc\./~rc./')   # the package's form: 1.4.0~rc.1
base=https://github.com/$repo/releases/download/v$version
curl -fL -O "$base/vakr_${debver}_amd64.deb" -O "$base/SHA256SUMS" -O "$base/SHA256SUMS.sig"
```

Tags are the version as written in `VERSION` (`v1.4.0`, `v1.4.0-rc.1`). The package file uses the Debian form, where `-rc.N` becomes `~rc.N`. With the GitHub CLI, `gh release download v$version --repo $repo` fetches the same files.

**Why not GitHub's "latest" links.** `/releases/latest/download/FILE` needs a file name without a version, and the package's name carries one. The latest links and `gh release download` without a tag also skip any release marked pre-release. The release list above works in every case.

## 2. Verify the download

Releases are trusted through an SSH signature over `SHA256SUMS` (ADR-026). The trusted key is in the repository's `packaging/release-signers` file, which the package later installs as `/opt/vakr/share/release-signers` for self-update. For this first install, fetch that file for the same tag, and compare its key fingerprint with the one the project owner published separately:

```sh
curl -fLO "https://raw.githubusercontent.com/robert-patrick-texas/vakr/v$version/packaging/release-signers"
# allowed-signers lines are "principal options keytype key"; print each key's fingerprint
grep -v '^#' release-signers | awk 'NF {print $3, $4}' | ssh-keygen -lf -
# compare with the fingerprint published in the README (SHA256:RNCDpt4j...0G5cQ)
ssh-keygen -Y verify -f release-signers -I vakr-release -n vakr-release \
    -s SHA256SUMS.sig < SHA256SUMS
sha256sum --check --ignore-missing SHA256SUMS
```

Both commands must succeed: `ssh-keygen` prints `Good "vakr-release" signature`, and `sha256sum` prints `OK` for the package. If either fails, do not install.

## 3. Install the package

```sh
sudo apt install ./vakr_${debver}_amd64.deb
```

`apt` installs the dependencies: `ca-certificates`, `openssh-client` (which provides `ssh-keygen` for release verification), `openssl` (field-kit encryption), `systemd`, and `tzdata` (the time zone database, for display and site time zones). It also installs the recommended `snmp` tools and `iputils-ping`, which the [field kit](field-data.md) uses, unless you pass `--no-install-recommends`.

## What the package installs

| Path | Contents | Owned by |
|---|---|---|
| `/opt/vakr/python/` | Bundled CPython 3.15 (python-build-standalone) | package |
| `/opt/vakr/venv/` | Locked virtual environment containing vakr | package |
| `/opt/vakr/share/defaults/` | Documented defaults for every option (CFGM-001) | package |
| `/opt/vakr/share/release-signers` | Trusted release signing keys (UPD-001) | package |
| `/opt/vakr/share/web/` | The web UI: static files that `vakr-api` serves at `/` beside the API (ADR-035) | package |
| `/opt/vakr/share/doc/web-licenses/` | Licence and notice files of the front-end packages bundled into the web UI | package |
| `/opt/vakr/share/systemd/`, `share/doc/`, `share/templates/` | Unit sources, license and changelog, config template | package |
| `/usr/bin/vakr` | Symlink to `/opt/vakr/venv/bin/vakr` | package |
| `/usr/lib/systemd/system/` | `vakr.target`, `vakr-collector.service` ([collector](collector.md)), `vakr-api.service` ([API](api.md)), `vakr-inventory.service`, `vakr-inventory.timer` ([inventory](inventory.md#every-hour-by-itself)), `vakr-update.service`, `vakr-update.timer` | package |
| `/usr/lib/sysusers.d/vakr.conf`, `/usr/lib/tmpfiles.d/vakr.conf` | Account and directory definitions | package |
| `/etc/vakr/config.toml` | Your settings, overrides only (mode `0640`, `root:vakr`) | you |
| `/etc/vakr/secrets/` | Credentials (mode `0750`, `root:vakr`) | you |
| `/etc/vakr/tls/ca.d/` | Extra trusted CA certificates (EGRESS-002) | you |
| `/var/lib/vakr/` | State and telemetry history (mode `0750`, `vakr:vakr`) | vakr |
| `/var/lib/vakr/inventory/` | The last good bundle from hirdir, and how the last pull, apply and report went ([inventory](inventory.md#taking-the-inventory-from-hirdir)); made by the first pull | vakr |
| `/var/cache/vakr/` | Downloaded and previous packages for rollback | vakr |
| `/var/lib/vakr-update/` | Self-update's record, lock, and pre-update backups (`backups/`, mode `0700`); only root may write here ([updates](updates.md#files)) | root |

The package also creates the system user and group `vakr` (home `/var/lib/vakr`, no login shell) and the groups `vakr-admin` (admin on the local API socket) and `vakr-view` (read-only on the socket, no file access).

`/etc/vakr/config.toml` is created only if it does not exist, and the package never overwrites it. It is deliberately not a dpkg conffile, so upgrades never stop to ask about it (CFGM-005). Defaults live in `/opt/vakr/share/defaults/`, so the file only needs the settings you change.

## First run

Nothing starts on installation (PKG-003). Check the installation first:

```sh
vakr --version
sudo vakr doctor          # one line per self-check
sudo vakr check health    # Nagios/CheckMK plugin output and exit code
```

**In an unprivileged LXC container, set `net.ipv4.ping_group_range` first.** vakr pings without root, through the kernel's ping sockets, and the kernel allows them only to the groups in that range. A container in its own user namespace does not inherit the host's value: it keeps the kernel default, `1 0`, which admits no group. `vakr doctor` then prints a line such as:

```console
[CRITICAL] icmp: unprivileged ICMP refused: the vakr service user (GID 987) is outside net.ipv4.ping_group_range 1 0; fix: echo 'net.ipv4.ping_group_range = 987 987' | sudo tee /etc/sysctl.d/99-vakr-icmp.conf && sudo sysctl --system
```

Run that fix inside the container, as shown. It lasts across restarts. Or set the same range in the container's configuration on the host, with the GID that `vakr doctor` names: `lxc.sysctl.net.ipv4.ping_group_range = 987 987` for LXC, or `incus config set NAME linux.sysctl.net.ipv4.ping_group_range "987 987"` for Incus. Then restart the container. The collector does not start until the range includes the `vakr` group ([ICMP: permissions](icmp.md#permissions-netipv4ping_group_range)).

Create the first admin account for the web UI with `sudo vakr setup`, which asks for the password twice and lists the remaining steps ([users](users.md)).

To give an operator administrative access to the local vakr API and TUI, add them to `vakr-admin`. For read-only access, which is all `vakr status` and `vakr tui` need, use `vakr-view`, which, unlike `vakr`, cannot read the SNMP credentials:

```sh
sudo usermod -aG vakr-admin alice
sudo usermod -aG vakr-view bob
```

To start monitoring:

1. Store the SNMP community with `sudo vakr config edit credentials.toml` ([credentials](credentials.md)).
2. List the devices with `sudo vakr config edit inventory.toml`, then run `vakr inventory validate`, `vakr inventory plan`, and `sudo vakr inventory apply` ([inventory](inventory.md)). To load a device list from a spreadsheet as UI-managed records instead, use `sudo vakr inventory import devices.csv` ([bulk import and export](inventory.md#bulk-import-and-export)).
3. Enable the collector and `vakr.target`, the unit that starts and stops all vakr services together: `sudo systemctl enable --now vakr-collector.service vakr.target` ([collector](collector.md)).
4. Watch the result with `vakr status` or `vakr tui` ([status and TUI](status-and-tui.md)).
5. Start the API for the web UI, integrations, and the local socket: `sudo systemctl enable --now vakr-api.service`, then put it behind TLS with a reverse proxy ([API](api.md), [web access](web-access.md)). The same service serves the web UI at the proxy's address; sign in with the account `vakr setup` created ([web UI](web-ui.md)).
6. Point your monitoring at vakr itself: `sudo vakr check health` for [CheckMK or Nagios](#monitoring-vakr-with-checkmk-or-nagios), and `GET /api/v1/metrics` for Prometheus ([metrics](metrics.md)).

A single node needs no `[node]` settings. To run a second position, install a second node the same way and follow [two positions](two-positions.md): one node is the primary, the other a peer, and each gets a replication token from the other.

## Monitoring vakr with CheckMK or Nagios

Run `vakr check health` every minute on each node. It prints one line in the Nagios plugin format and exits with 0 (OK), 1 (WARNING), 2 (CRITICAL), or 3 (UNKNOWN). Run it as root, because it reads vakr's own files. The line starts with the worst problem:

```text
VAKR CRITICAL - services: vakr-collector.service failed (start-limit-hit); see `sudo systemctl status vakr-collector.service` and `sudo journalctl -u vakr-collector.service`; ...
```

**The `services` check** asks systemd about the collector and the API:

| systemd says | Result |
|---|---|
| `failed`: systemd gave up on the service | CRITICAL, with the reason and the commands to run next. For exit code 78, a failed startup check, it names the cause: a saved file, the API's address, port or socket (`sudo vakr config validate` shows each), or, when the files pass, maybe a database schema (`sudo vakr db status`) ([Appendix E.50](../../tool-blueprint.md#e50-the-traceability-record-smaller-fixes-and-test-races) decision 4). |
| `inactive`: a person stopped it, or nothing started it | No alarm from this check. For the collector, the `collector` check warns (below) |
| `activating` or `deactivating`: it starts, stops, or waits for its next try | No alarm. A service that can't start becomes `failed` after five starts in ten minutes. |
| `failed`, but the service is disabled or masked | No alarm from this check. For the collector, the `collector` check warns, with systemd's reason (below) |
| No answer within 2 seconds, or no systemd, as in a container | No alarm, and the line says so |

`systemctl stop` doesn't clear a failure. Correct the cause and restart the service. If you don't want the API to run, disable it.

**The `collector` check** warns when a collector that has reported before does not run any more. It doesn't matter who stopped it, or whether the stop was clean: nobody polls the devices of this node then.

```text
VAKR WARNING - collector: vakr-collector.service does not run, so no device is polled; the last report of the collector is 12 min old; run `sudo systemctl start vakr-collector.service`; ...
```

- The warning begins 3 minutes after the last report, so a restart or an update raises none. It ends when the service starts.
- The line names the command for a service that is stopped, disabled or masked. It also names `vakr.target` when that is disabled, because then no reboot starts the collector.
- It also warns when systemd has tried 3 times or more to start the collector again, and when the collector runs and has sent no report for 3 minutes.
- On a host where systemd gives no answer, the line gives the age of the last report alone.
- A node whose collector never ran raises no alarm. Neither does one whose start waits at a boot, such as for the network.
- To take a collector out of use for good, [retire it](two-positions.md#retiring-a-collector), and remove vakr from its node. A peer that was stopped first never hears that it is retired, so this check goes on warning there.

**The `time_sync` check** asks `timedatectl` whether this host's clock is synchronized. vakr stamps each poll with this clock, so a clock out of step moves the poll times and the graphs. The question stays on the host: the check sends no packet (SVC-007).

| `timedatectl` says | Result |
|---|---|
| `NTPSynchronized=yes` | OK: `the clock is synchronized` |
| `NTPSynchronized=no` | WARNING. Collection goes on. `timedatectl status` shows the time service; start or correct it. |
| No answer within 2 seconds, or no `timedatectl` | No alarm, and the line says `not known` and why |

**The `next_start` check** finds a mistake that waits for the next restart or reboot. The services read their files only when they start, so they run on after somebody saves a mistake:

```text
VAKR WARNING - next_start: a service would refuse the saved files at its next start: configuration invalid: invalid inventory file: 1 problem; run `sudo vakr config validate`; ...
```

| Result | Meaning |
|---|---|
| OK | The services that run or are enabled would take their files. |
| WARNING | One of them would refuse a file and stay down. `sudo vakr config validate` names the file and the mistake. Correct it before you restart anything or reboot the host, and run the command again: it shows one kind of mistake at a time. |
| UNKNOWN | This account can't read one of the files, so it can't say. |

The line never quotes a file, because it goes to your monitoring system, and somebody may have typed a community where a name belongs.

The check also finds a file that root can read and the services can't, such as one with mode `0600`. [`vakr config edit`](updates.md#editing-a-configuration-file) keeps such mistakes from being saved at all.

**A monitoring agent with an account of its own,** such as `nagios`, needs a `sudo` rule for this one command. Put it in a file such as `/etc/sudoers.d/vakr-health`, with `sudo visudo -f`, and let the agent run `sudo /usr/bin/vakr check health`:

```text
nagios ALL=(root) NOPASSWD: /usr/bin/vakr check health
```

The `vakr-view` group is enough for [`vakr status`](status-and-tui.md#exit-status), but not for this command. Such an account can't read vakr's files, so most checks answer UNKNOWN, such as "this account can't read /var/lib/vakr/metadata.db; run as root". The line is never OK.

**The `collector` check** gives the collector's own state and the reasons for it. It is WARNING for a degraded or overloaded collector, such as `collector: degraded: 12 collector-side failures in the last 60 s (snmp_transport 12)`, and never CRITICAL, because collection goes on. [When the collector is degraded](collector.md#when-the-collector-is-degraded) says what each reason means.

**The web UI and the API** show a dead collector from its own last report: **Unavailable** at once after a clean stop, and after a crash once the report is 150 seconds old. Its devices show **Unknown**, never **Down**. The Health page runs these checks too, for admins, as the `vakr` account and without `api`, so a check that needs root can read otherwise. The page can't show that `vakr-api` itself is dead, because then no page loads. So let your monitoring run the command.

## Automatic updates

`vakr-update.timer` checks for a newer signed release once a day, at a random time spread over four hours, and catches up after downtime (UPD-003). It ships disabled. To turn it on:

```sh
sudo systemctl enable --now vakr-update.timer
systemctl list-timers vakr-update.timer      # shows the next run
journalctl -u vakr-update.service            # what each run did
```

`sudo systemctl disable --now vakr-update.timer` turns it off again. To keep a host on one version while the timer runs, set `[update] hold_version` in `/etc/vakr/config.toml` (UPD-008).

## Proxies, TLS inspection, and updates

Self-update, manual updates with `vakr self-update`, offline installs, and rollback are described in the [updates guide](updates.md). In short:

- **Proxy:** set `[network] https_proxy` (and `no_proxy`) in `/etc/vakr/config.toml`, or the standard `HTTPS_PROXY` and `NO_PROXY` environment variables (EGRESS-001).
- **Enterprise TLS inspection:** trust the proxy's CA with `sudo vakr tls trust-ca FILE`, which installs it in `/etc/vakr/tls/ca.d/` after you confirm its fingerprint (EGRESS-003). Certificate verification can never be turned off.
- **Diagnosis:** `vakr doctor` checks DNS, the proxy, the TLS handshake, and GitHub reachability step by step (EGRESS-005).

## Upgrade, removal, and purge

| Command | What happens |
|---|---|
| `sudo apt install ./vakr_<newer>_amd64.deb`, or `vakr self-update` | Replaces `/opt/vakr`. Your settings are kept: files in an older format are rewritten in the new one, with a backup. Only the services that were running are restarted: one that you stopped stays stopped. Read the last lines that `apt` prints: if they say `NOT FINISHED`, [don't restart vakr](updates.md#when-a-configuration-file-is-refused) before you have done what they say. |
| `sudo apt remove vakr` | Stops vakr's units and removes `/opt/vakr` and the integration files. Keeps `/etc/vakr`, `/var/lib/vakr`, and `/var/cache/vakr` (PKG-005). |
| `sudo apt purge vakr` | Also removes `/etc/vakr`, `/var/cache/vakr`, and your enablement links for vakr units. Keeps the telemetry history in `/var/lib/vakr` and prints a notice (PKG-005). |

The `vakr` user and groups stay after a purge, so files left in `/var/lib/vakr` keep an owner. To delete the history as well, run `sudo rm -r /var/lib/vakr` after the purge.

Maintainers: the build and release process is in [Releasing vakr](../development/release.md).
